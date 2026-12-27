"""Compares the 50 items that a separate agent labeled with the drafted labels.

Usage: python eval/agreement.py
"""

import json
from pathlib import Path

LABELS = Path(__file__).parent / "labels"
Link = tuple[str, str, str]


def read_links(name: str, table_key: str) -> dict[str, set[Link]]:
    """The links of each item. The second reader wrote model names without their project."""
    labels = map(json.loads, (LABELS / name).read_text().splitlines())
    return {
        label["id"]: {(e[table_key].rpartition(".")[2], e["column"], e["kind"]) for e in label["edges"]}
        for label in labels
    }


def main() -> None:
    drafted = read_links("tuva_labels.jsonl", "upstream")
    second = read_links("tuva_second_reading.jsonl", "from")
    for item, links in second.items():
        for link in sorted(links ^ drafted[item]):
            print(f"{item}: {link} is only in {'the second reading' if link in links else 'the draft'}")
    same = sum(links == drafted[item] for item, links in second.items())
    shared = sum(len(links & drafted[item]) for item, links in second.items())
    either = sum(len(links | drafted[item]) for item, links in second.items())
    print(f"{same} of {len(second)} items the same, {shared} of {either} links")


if __name__ == "__main__":
    main()
