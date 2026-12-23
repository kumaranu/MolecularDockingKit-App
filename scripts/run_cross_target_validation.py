#!/usr/bin/env python3
"""Run bounded active/decoy validation across selected DUD-E targets."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.run_dude_screening import run_screening


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", nargs="+", default=["egfr"])
    parser.add_argument("--active-limit", type=int, default=10)
    parser.add_argument("--decoy-limit", type=int, default=50)
    parser.add_argument("--docking-runs", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/cross-target-validation"))
    args = parser.parse_args()
    reports = []
    for target in args.targets:
        try:
            report = run_screening(
                target,
                args.active_limit,
                args.decoy_limit,
                args.docking_runs,
                42,
                1797983557,
            )
        except Exception as exc:
            reports.append({"target_id": target, "status": "failed", "error": str(exc) or type(exc).__name__})
        else:
            reports.append({"target_id": target, "status": "completed", "report": report})
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "report.json").write_text(json.dumps({"targets": reports}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"target_count": len(reports)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
