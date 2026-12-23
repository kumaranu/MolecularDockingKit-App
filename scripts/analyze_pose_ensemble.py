#!/usr/bin/env python3
"""Analyze a set of RMSD values from a pilot or redocking ensemble."""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path


def summarize_values(values: list[float]) -> dict:
    ordered = sorted(values)
    return {
        "count": len(values),
        "mean": sum(values) / len(values) if values else None,
        "median": statistics.median(values) if values else None,
        "minimum": min(values) if values else None,
        "maximum": max(values) if values else None,
        "p25": ordered[len(ordered) // 4] if ordered else None,
        "p75": ordered[(3 * len(ordered)) // 4] if ordered else None,
    }


def analyze(report: dict, threshold: float) -> dict:
    rmsds = []
    score_rmsds = []
    for run in report.get("runs", []):
        result = run.get("result", {})
        redocking = result.get("redocking", {})
        score_rmsd = redocking.get("heavy_atom_rmsd_angstrom")
        if isinstance(score_rmsd, (int, float)):
            score_rmsds.append(float(score_rmsd))
        for rmsd in redocking.get("pose_rmsds_angstrom", []):
            if isinstance(rmsd, (int, float)):
                rmsds.append(float(rmsd))
    if not rmsds:
        rmsds = score_rmsds
    return {
        "threshold_angstrom": threshold,
        "pose_rmsd": summarize_values(rmsds),
        "score_ranked_rmsd": summarize_values(score_rmsds),
        "pose_success_count": sum(value <= threshold for value in rmsds),
        "pose_success_rate": sum(value <= threshold for value in rmsds) / len(rmsds) if rmsds else None,
        "score_ranked_success_count": sum(value <= threshold for value in score_rmsds),
        "score_ranked_success_rate": sum(value <= threshold for value in score_rmsds) / len(score_rmsds) if score_rmsds else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--threshold", type=float, default=2.0)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    analysis = analyze(report, args.threshold)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(analysis, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(analysis, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
