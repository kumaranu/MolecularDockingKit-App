#!/usr/bin/env python3
"""Plan random and scaffold QSAR splits."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.qsar_splits import random_split, scaffold_split


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--smiles-column", default="smiles")
    parser.add_argument("--test-fraction", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    delimiter = "\t" if args.dataset.suffix.lower() in {".tsv", ".txt"} else ","
    with args.dataset.open("r", encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source, delimiter=delimiter))
    smiles_values = [row[args.smiles_column] for row in rows]
    report = {
        "row_count": len(smiles_values),
        "test_fraction": args.test_fraction,
        "seed": args.seed,
        "random": random_split(smiles_values, args.test_fraction, args.seed),
        "scaffold": scaffold_split(smiles_values, args.test_fraction, args.seed),
        "limitations": [
            "Split plan does not establish independence or remove hidden target leakage.",
            "Use predeclared splits and independent holdout data.",
        ],
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
