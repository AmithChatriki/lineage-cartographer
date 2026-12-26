"""Scores the three risk flags on planted issues and look-alikes.

A flag counts only if the unedited project did not raise it. A planted case is
caught when a new flag names its model, and its column where it has one. A
look-alike is a false alarm when it raises any new flag of its rule.

Usage: python eval/flags.py [--held-out]
"""

import argparse
import gzip
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path

from cartographer.flags import Flag, Rule, find_flags
from cartographer.manifest import read
from cartographer.project import trace_project
from flag_cases import CASES, Case, edited

MANIFEST = Path(__file__).parents[1] / "projects" / "tuva" / "manifest.json.gz"
TUVA_MARTS = ("models/core/final/*",)


def flags(raw: dict, rule: Rule) -> Counter:
    """The flags of one rule, without their lines, which an edit can move."""
    manifest = read(raw)
    found = find_flags(manifest, trace_project(manifest), TUVA_MARTS)
    return Counter(Flag(f.rule, f.model, f.message, f.column) for f in found if f.rule is rule)


@cache
def published() -> dict:
    return json.loads(gzip.open(MANIFEST).read())


@cache
def published_flags(rule: Rule) -> Counter:
    return flags(published(), rule)


def new_flags(case: Case) -> list[Flag]:
    return list((flags(edited(published(), case), case.rule) - published_flags(case.rule)).elements())


def is_right(case: Case, new: list[Flag]) -> bool:
    if not case.planted:
        return not new
    return any(f.model.rpartition(".")[2] == case.model and case.column in (None, f.column) for f in new)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--held-out", action="store_true")
    held_out = parser.parse_args().held_out

    cases = [case for case in CASES if case.held_out == held_out]
    with ProcessPoolExecutor() as pool:
        results = list(zip(cases, pool.map(new_flags, cases)))

    print("| Flag | Planted issues caught | False alarms on look-alikes |\n|---|---|---|")
    for rule in Rule:
        planted = [is_right(case, new) for case, new in results if case.rule is rule and case.planted]
        alarms = [not is_right(case, new) for case, new in results if case.rule is rule and not case.planted]
        print(f"| {rule} | {sum(planted)} of {len(planted)} | {sum(alarms)} of {len(alarms)} |")
    # What went wrong is shown on dev only, so that nobody tunes on the held-out cases.
    for case, new in results if not held_out else []:
        if not is_right(case, new):
            print(f"\n{case.id} {case.what}: " + ("missed" if case.planted else "false alarm"))
            print("\n".join(f"  {f.model.rpartition('.')[2]}: {f.message}" for f in new[:3]))


if __name__ == "__main__":
    main()
