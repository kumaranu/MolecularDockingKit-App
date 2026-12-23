#!/usr/bin/env python3
"""Build a reproducible DUD-E benchmark manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import benchmark_cases, targets


def file_hash(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_manifest(target_id: str | None) -> dict:
    cases = benchmark_cases.CASES
    if target_id:
        cases = [case for case in cases if case["id"] == target_id]
    entries = []
    for case in cases:
        files = {}
        for filename in (
            "receptor.pdb",
            "crystal_ligand.mol2",
            "actives_final.ism",
            "decoys_final.ism",
        ):
            try:
                path = targets.benchmark_input(case["id"], filename)
            except (OSError, ValueError):
                path = None
            files[filename] = {
                "sha256": file_hash(path) if path is not None else None,
                "download_url": (
                    f"https://dude.docking.org/targets/{case['id']}/{filename}"
                ),
            }
        entries.append({
            "target_id": case["id"],
            "name": case["name"],
            "category": case["category"],
            "pdb": case["pdb"],
            "files": files,
        })
    return {"benchmark": "DUD-E", "targets": entries}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target")
    parser.add_argument("--output", type=Path, default=Path("benchmarks/dude-manifest"))
    args = parser.parse_args()
    report = build_manifest(args.target)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "manifest.json").write_text(
        json.dumps(report, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"target_count": len(report["targets"])}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
