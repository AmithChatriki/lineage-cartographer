"""Has Claude explain the 40 items, then checks every claim. The first three commands spend money.

Usage: python eval/explanations.py judge       asks the judge about 136 claims that a second reader has read
       python eval/explanations.py dev         explains the 20 development items twice
       python eval/explanations.py held-out    explains the 20 held-out items three times, once only
       python eval/explanations.py cost        says what the two would cost, without calling Claude
       python eval/explanations.py report SPLIT
       python eval/explanations.py sample      writes 60 claims for a second reader
       python eval/explanations.py agreement   compares that reader with the judge

Calls use the credentials that the Anthropic library finds, and stop before the
total in .cartographer-spend.jsonl can pass $1.
"""

import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from cartographer.budget import Budget, LimitReached, cost
from cartographer.explain import (
    MODEL, Claim, NoAnswer, connect, explain, framed, judging_request, most_cost, verdict, writing_request,
)
from cartographer.grounding import problems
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


def judge(client, budget: Budget, item: dict, claim: Claim, projects: Projects) -> dict:
    node, column, manifest, model = projects.of(item)
    found = problems(claim, node, column, manifest, model)
    # A claim that cites nothing has nothing to be judged against.
    judged = verdict(client, budget, claim, node.sql.splitlines()) if claim.lines else {"supported": False}
    return {"text": claim.text, "lines": claim.lines, "frame": claim.frame, "problems": found, **judged}


def judge_against_reader(client, budget: Budget, projects: Projects) -> str:
    """How often the judge says the same as a separate agent that read these development claims."""
    items = {item["id"]: item for item in read_jsonl(ITEMS)}
    read = read_jsonl(DEV_READ)

    def ruled(row: dict) -> dict:
        claim = Claim(row["claim"], tuple(row["lines"]), tuple(row["frame"]))
        return verdict(client, budget, claim, projects.of(items[row["id"]])[0].sql.splitlines())

    with ThreadPoolExecutor(4) as pool:
        verdicts = list(pool.map(ruled, read))
    apart = [{**row, "judge": found["supported"], "why": found["why"]}
             for row, found in zip(read, verdicts) if found["supported"] != row["supported"]]
    (RESULTS / "judge_dev.json").write_text(json.dumps(apart, indent=1) + "\n")
    strict = sum(row["supported"] for row in apart)
    return (f"The judge and the reader agree on {share(len(read) - len(apart), len(read))}. "
            f"The judge alone turns down {strict}, and alone accepts {len(apart) - strict}.")


def run(split: str, client, budget: Budget, projects: Projects) -> dict:
    items = [item for item in read_jsonl(ITEMS) if item["split"] == split]

    def one(job: tuple[dict, int]) -> dict:
        item, number = job
        record = {"id": item["id"], "run": number}
        try:
            written = explain(client, budget, *projects.of(item))
            claims = [judge(client, budget, item, claim, projects) for claim in written.claims]
        except (NoAnswer, LimitReached) as reason:
            return {**record, "failed": str(reason)}
        return {**record, "cost": written.cost, "seconds": round(written.seconds, 2), "claims": claims}

    with ThreadPoolExecutor(4) as pool:
        records = list(pool.map(one, [(item, number) for number in range(RUNS[split]) for item in items]))
        by_id = {item["id"]: item for item in items}
        sound = [(by_id[record["id"]], Claim(claim["text"], tuple(claim["lines"]), tuple(claim["frame"])))
                 for record in records for claim in record.get("claims", [])
                 if claim["supported"] and not claim["problems"]]
        broken = break_claims(sound, projects)
        judged = pool.map(lambda case: judge(client, budget, case[0], case[1], projects), broken)
        tested = [{"id": item["id"], "how": how, **result} for (item, _, how), result in zip(broken, judged)]
    return {"model": MODEL, "date": date.today().isoformat(), "explanations": records, "broken": tested}


def share(count: int, total: int) -> str:
    return f"{count} of {total}" + (f" ({100 * count / total:.0f}%)" if total else "")


def report(split: str, results: dict) -> str:
    facts = {item["id"]: item["facts"] for item in read_jsonl(ITEMS)}
    written = [record for record in results["explanations"] if "claims" in record]
    claims = [claim for record in written for claim in record["claims"]]
    clean = [r for r in written if all(c["supported"] and not c["problems"] for c in r["claims"])]
    present = wanted = 0
    for record in written:
        cited = {line for claim in record["claims"] if claim["supported"] for line in claim["lines"]}
        wanted += len(facts[record["id"]])
        present += sum(bool(cited & set(fact["lines"])) for fact in facts[record["id"]])
    invented = sum("no link leads to" in problem for claim in claims for problem in claim["problems"])
    caught = [case for case in results["broken"] if case["problems"] or not case["supported"]]
    seconds = sorted(record["seconds"] for record in written)
    spent = sum(record["cost"] for record in written)
    return "\n".join([
        f"{split}, {results['model']}, {results['date']}",
        f"Explanations written: {share(len(written), len(results['explanations']))}",
        f"Claims supported, by the judge: {share(sum(c['supported'] for c in claims), len(claims))}",
        f"Claims that pass every rule: {share(sum(not c['problems'] for c in claims), len(claims))}",
        f"Claims naming an upstream column the graph lacks: {invented}",
        f"Required facts present: {share(present, wanted)}",
        f"Broken claims caught: {share(len(caught), len(results['broken']))}",
        f"Explanations with no fault: {share(len(clean), len(written))}",
        f"Cost for each of those: ${spent / len(clean):.5f}" if clean else "No explanation passed every check",
        f"Time to write one: 95% took at most {seconds[int(len(seconds) * 0.95) - 1]} s" if seconds else "",
    ])


def expected_cost(projects: Projects) -> str:
    """Assumes three characters a token, 600 tokens for each answer, four claims for each explanation."""
    likely = worst = 0.0
    for item in read_jsonl(ITEMS):
        runs = RUNS[item["split"]]
        writing = writing_request(*projects.of(item))
        judging = judging_request(Claim("x" * 150, (1, 2, 3, 4, 5)), projects.of(item)[0].sql.splitlines())
        for request, calls in ((writing, runs), (judging, 4 * runs)):
            likely += calls * cost(len(json.dumps(request)) // 3, 600)
            worst += calls * most_cost(request)
    for request in [judging] * BROKEN * 2:
        likely += cost(len(json.dumps(request)) // 3, 600)
        worst += most_cost(request)
    return f"Both splits: about ${likely:.2f}, and at the very most ${worst:.2f}. The limit is $1.00 in total."


def sample(results: dict) -> None:
    """Sixty claims with their lines and no verdict, for a reader who has not seen the judge's."""
    projects, items = Projects(), {item["id"]: item for item in read_jsonl(ITEMS)}
    claims = [(record["id"], claim) for record in results["explanations"] for claim in record.get("claims", [])]
    claims += [(case["id"], case) for case in results["broken"]]
    with READER.open("w") as out:
        for number, (id, claim) in enumerate(random.Random(7).sample(claims, 60), 1):
            sql = projects.of(items[id])[0].sql.splitlines()
            shown = {line: sql[line - 1] for line in sorted({*claim["lines"], *claim["frame"]})}
            out.write(json.dumps({"id": f"C{number:02}", "claim": claim["text"], "lines": shown}) + "\n")


def agreement(results: dict) -> str:
    claims = [claim for record in results["explanations"] for claim in record.get("claims", [])] + results["broken"]
    verdicts = {(claim["text"], *sorted({*claim["lines"], *claim["frame"]})): claim["supported"] for claim in claims}
    given = {row["id"]: (row["claim"], *map(int, row["lines"])) for row in read_jsonl(READER)}
    answers = {row["id"]: row["supported"] for row in read_jsonl(READ)}
    same = [id for id, key in given.items() if verdicts[key] == answers[id]]
    apart = sorted(set(given) - set(same))
    return f"The reader and the judge agree on {share(len(same), len(given))}. Apart on: {', '.join(apart) or 'none'}"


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
        print(report(command, json.loads(path.read_text())))
        print(f"\nSpent so far: ${budget.spent:.4f} of ${budget.limit:.2f}")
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
