"""Has Claude explain the 40 items, then checks every claim. The first three commands spend money.

Usage: python eval/explanations.py judge       asks the judge about 296 claims that a second reader has read
       python eval/explanations.py dev         explains the 20 development items twice
       python eval/explanations.py held-out    explains the 20 held-out items three times, once only
       python eval/explanations.py cost        says what the two would cost, without calling Claude
       python eval/explanations.py report SPLIT
       python eval/explanations.py sample      writes 90 claims for a second reader, 60 of them shown to the user
       python eval/explanations.py agreement   says how many of the 60 that reader supports

Calls use the credentials that the Anthropic library finds, and stop before the
total in .cartographer-spend.jsonl can pass $1.
"""

import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date
from pathlib import Path

from cartographer.budget import Budget, LimitReached, cost
from cartographer.check import Checked, check, judge, judging_request
from cartographer.explain import Claim, MODEL, NoAnswer, connect, explain, framed, most_cost, writing_request
from cartographer.manifest import load
from cartographer.project import trace_project

ROOT = Path(__file__).parents[1]
ITEMS = ROOT / "eval" / "labels" / "explanation_items.jsonl"
RESULTS = ROOT / "eval" / "results"
DEV_READ = ROOT / "eval" / "labels" / "dev_claims_read.jsonl"
READER = ROOT / "eval" / "labels" / "claims_to_read.jsonl"
READ = ROOT / "eval" / "labels" / "claims_read.jsonl"
RUNS = {"dev": 2, "held-out": 3}
BROKEN = 30
# How many claims the second reader gets: shown ones, and others mixed in so that a yes is not a safe guess.
SHOWN, OTHERS = 60, 30


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


class Projects:
    """The traced projects, and the SQL, model and links behind an item."""

    def __init__(self) -> None:
        self.manifests = {name: load(ROOT / "projects" / name / "manifest.json.gz") for name in ("tuva", "nba")}
        self.traced = {name: trace_project(manifest) for name, manifest in self.manifests.items()}

    def of(self, item: dict) -> tuple:
        manifest = self.manifests[item["project"]]
        return manifest.nodes[item["model"]], item["column"], manifest, self.traced[item["project"]][item["model"]]


def break_claims(claims: list[tuple[dict, Claim]], projects: Projects) -> list[tuple[dict, Claim, str]]:
    """Makes true claims false: half cite other lines, half name another column of the same model."""
    chosen = random.Random(7)
    broken = []
    for item, claim in chosen.sample(claims, len(claims)):
        node, _, manifest, model = projects.of(item)
        sql = node.sql.splitlines()
        if len(broken) == BROKEN:
            break
        if len(broken) % 2 == 0:
            far = [number for number, line in enumerate(sql, 1)
                   if line.strip() and all(abs(number - cited) > 2 for cited in claim.lines)]
            if len(far) >= len(claim.lines):
                moved = framed(claim.text, set(chosen.sample(far, len(claim.lines))), node, manifest)
                # The lines looked up for the new citation may be the right ones after all.
                if not set(moved.shown) & set(claim.lines):
                    broken.append((item, moved, "citation moved"))
            continue
        named = [name for name in model.columns if f"`{name}`" in claim.text]
        others = [name for name in model.columns if name not in claim.text]
        if named and others:
            swapped = claim.text.replace(f"`{chosen.choice(named)}`", f"`{chosen.choice(others)}`")
            broken.append((item, Claim(swapped, claim.lines, claim.frame), "column swapped"))
    return broken


def as_record(found: Checked) -> dict:
    record = asdict(found)
    return {**record.pop("claim"), **record}


def claim_of(record: dict) -> Claim:
    return Claim(record["text"], tuple(record["lines"]), tuple(record["frame"]))


def holds(record: dict) -> bool:
    return record["supported"] and not record["problems"]


def judge_against_reader(client, budget: Budget, projects: Projects) -> str:
    """How often the judge says the same as a separate agent that read these development claims."""
    items = {item["id"]: item for item in read_jsonl(ITEMS)}
    read = read_jsonl(DEV_READ)

    with ThreadPoolExecutor(4) as pool:
        verdicts = list(pool.map(
            lambda row: judge(client, budget, claim_of(row), projects.of(items[row["id"]])[0]), read))
    apart = [{**row, "judge": supported, "why": why}
             for row, (supported, why, _) in zip(read, verdicts) if supported != row["supported"]]
    (RESULTS / "judge_dev.json").write_text(json.dumps(apart, indent=1) + "\n")
    strict = sum(row["supported"] for row in apart)
    return (f"The judge and the reader agree on {share(len(read) - len(apart), len(read))}. "
            f"The judge alone turns down {strict}, and alone accepts {len(apart) - strict}.")


def run(split: str, client, budget: Budget, projects: Projects) -> dict:
    items = [item for item in read_jsonl(ITEMS) if item["split"] == split]

    def one(job: tuple[dict, int]) -> dict:
        item, number = job
        record = {"id": item["id"], "run": number}
        began = time.monotonic()
        try:
            written = explain(client, budget, *projects.of(item))
            checked = check(client, budget, written.claims, *projects.of(item))
        except (NoAnswer, LimitReached) as reason:
            return {**record, "failed": str(reason)}
        return {**record, "cost": written.cost + sum(found.cost for found in checked),
                "seconds": round(time.monotonic() - began, 2), "claims": [as_record(found) for found in checked]}

    def catch(case: tuple[dict, Claim, str]) -> list[dict]:
        item, claim, how = case
        try:
            [found] = check(client, budget, [claim], *projects.of(item))
        except (NoAnswer, LimitReached) as reason:
            # The explanations are paid for by now, so one lost case must not lose them.
            print(f"A broken claim was not checked: {reason}", file=sys.stderr)
            return []
        return [{"id": item["id"], "how": how, **as_record(found)}]

    # Two at a time, because each asks about four claims at once.
    with ThreadPoolExecutor(2) as pool:
        records = list(pool.map(one, [(item, number) for number in range(RUNS[split]) for item in items]))
        by_id = {item["id"]: item for item in items}
        sound = [(by_id[record["id"]], claim_of(claim))
                 for record in records for claim in record.get("claims", []) if holds(claim)]
        tested = [case for found in pool.map(catch, break_claims(sound, projects)) for case in found]
    return {"model": MODEL, "date": date.today().isoformat(), "explanations": records, "broken": tested}


def share(count: int, total: int) -> str:
    return f"{count} of {total}" + (f" ({100 * count / total:.0f}%)" if total else "")


def counted(results: dict) -> tuple[int, int, int, int]:
    """Claims shown, claims written, required facts present in what is shown, and required facts."""
    facts = {item["id"]: item["facts"] for item in read_jsonl(ITEMS)}
    shown = claims = present = wanted = 0
    for record in results["explanations"]:
        kept = [claim for claim in record.get("claims", []) if holds(claim)]
        cited = {line for claim in kept for line in claim["lines"]}
        shown += len(kept)
        claims += len(record.get("claims", []))
        # An explanation that was not written has none of its facts.
        wanted += len(facts[record["id"]])
        present += sum(bool(cited & set(fact["lines"])) for fact in facts[record["id"]])
    return shown, claims, present, wanted


def ready(results: dict) -> bool:
    """Whether a development run is good enough to use up the one held-out run."""
    shown, claims, present, wanted = counted(results)
    caught = sum(not holds(case) for case in results["broken"])
    return shown >= 0.85 * claims and present >= 0.8 * wanted and caught >= 0.9 * BROKEN


def report(split: str, results: dict) -> str:
    written = [record for record in results["explanations"] if "claims" in record]
    claims = [claim for record in written for claim in record["claims"]]
    shown, _, present, wanted = counted(results)
    losing = sum(not all(map(holds, record["claims"])) for record in written)
    invented = sum("no link leads to" in problem for claim in claims for problem in claim["problems"])
    seconds = sorted(record["seconds"] for record in written)
    return "\n".join([
        f"{split}, {results['model']}, {results['date']}",
        f"Explanations written: {share(len(written), len(results['explanations']))}",
        f"Claims the judge supports: {share(sum(claim['supported'] for claim in claims), len(claims))}",
        f"Claims that pass every rule: {share(sum(not claim['problems'] for claim in claims), len(claims))}",
        f"Claims shown, because they pass both: {share(shown, len(claims))}",
        f"Claims left out: {share(len(claims) - shown, len(claims))}",
        f"Explanations that lose one or more claims: {share(losing, len(written))}",
        f"Claims naming an upstream column the graph lacks: {invented}",
        f"Required facts present in what is shown: {share(present, wanted)}",
        f"Explanations with fewer than two claims left: {sum(sum(map(holds, r['claims'])) < 2 for r in written)}",
        f"Broken claims caught: {share(sum(not holds(case) for case in results['broken']), len(results['broken']))}",
        f"Cost of one, checks included: ${sum(record['cost'] for record in written) / max(1, len(written)):.5f}",
        f"Time for one: 95% took at most {seconds[int(len(seconds) * 0.95) - 1]} s" if seconds else "",
    ])


def expected_cost(projects: Projects) -> str:
    """Assumes three characters a token, 600 tokens for each answer, four claims for each explanation."""
    likely = worst = 0.0
    for item in read_jsonl(ITEMS):
        runs = RUNS[item["split"]]
        writing = writing_request(*projects.of(item))
        judging = judging_request(Claim("x" * 150, tuple(range(1, 9))), projects.of(item)[0])
        for request, calls in ((writing, runs), (judging, 4 * runs)):
            likely += calls * cost(len(json.dumps(request)) // 3, 600)
            worst += calls * most_cost(request)
    for request in [judging] * BROKEN * 2:
        likely += cost(len(json.dumps(request)) // 3, 600)
        worst += most_cost(request)
    return f"Both splits: about ${likely:.2f}, and at the very most ${worst:.2f}. The limit is $1.00 in total."


def sample(results: dict) -> None:
    """The claims to read, with their lines and nothing to say which of them were shown."""
    projects, items = Projects(), {item["id"]: item for item in read_jsonl(ITEMS)}
    claims = [(record["id"], claim) for record in results["explanations"] for claim in record.get("claims", [])]
    claims += [(case["id"], case) for case in results["broken"]]
    chosen = random.Random(7)
    picked = chosen.sample([case for case in claims if holds(case[1])], SHOWN)
    picked += chosen.sample([case for case in claims if not holds(case[1])], OTHERS)
    with READER.open("w") as out:
        for number, (id, claim) in enumerate(chosen.sample(picked, len(picked)), 1):
            sql = projects.of(items[id])[0].sql.splitlines()
            shown = {line: sql[line - 1] for line in claim_of(claim).shown}
            out.write(json.dumps({"id": f"C{number:02}", "claim": claim["text"], "lines": shown}) + "\n")


def agreement(results: dict) -> str:
    claims = [claim for record in results["explanations"] for claim in record.get("claims", [])] + results["broken"]
    checked = {(claim["text"], *claim_of(claim).shown): claim for claim in claims}
    answers = {row["id"]: row["supported"] for row in read_jsonl(READ)}
    read = [(checked[(row["claim"], *map(int, row["lines"]))], answers[row["id"]]) for row in read_jsonl(READER)]
    shown = [answer for claim, answer in read if holds(claim)]
    same = sum(claim["supported"] == answer for claim, answer in read)
    return (f"Of the claims shown to the user, the reader supports {share(sum(shown), len(shown))}\n"
            f"The reader and the judge agree on {share(same, len(read))}")


def main() -> int:
    command, *rest = sys.argv[1:] or ["help"]
    if command == "cost":
        print(expected_cost(Projects()))
    elif command == "judge":
        budget = Budget(ROOT / ".cartographer-spend.jsonl")
        print(judge_against_reader(connect(), budget, Projects()))
        print(f"Spent so far: ${budget.spent:.4f} of ${budget.limit:.2f}")
    elif command in RUNS:
        path = RESULTS / f"explanations_{command}.json"
        if command == "held-out" and path.exists():
            print("The held-out items were already explained once, and are not run again.", file=sys.stderr)
            return 1
        client = connect()
        budget = Budget(ROOT / ".cartographer-spend.jsonl")
        path.write_text(json.dumps(run(command, client, budget, Projects()), indent=1) + "\n")
        results = json.loads(path.read_text())
        print(report(command, results))
        print(f"\nSpent so far: ${budget.spent:.4f} of ${budget.limit:.2f}\n")
        if command == "dev" and not ready(results):
            print("Not good enough yet to use up the held-out items.", file=sys.stderr)
            return 1
    elif command == "report" and rest:
        print(report(rest[0], json.loads((RESULTS / f"explanations_{rest[0]}.json").read_text())))
    elif command in ("sample", "agreement"):
        results = json.loads((RESULTS / "explanations_held-out.json").read_text())
        if command == "sample":
            sample(results)
        else:
            print(agreement(results))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except NoAnswer as reason:
        sys.exit(str(reason))
