#!/usr/bin/env python3
"""Run a bounded DUD-E active/decoy docking benchmark."""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import targets, worker
from scripts.calculate_screening_metrics import calculate


def parse_ism(path: Path) -> list[tuple[str, str]]:
    compounds = []
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        fields = line.split()
        if len(fields) < 2:
            continue
        smiles = fields[0]
        name = fields[2] if len(fields) > 2 else fields[1]
        compounds.append((name, smiles))
    return compounds


def run_screening(
    target_id: str,
    active_limit: int,
    decoy_limit: int,
    docking_runs: int,
    conformer_seed: int,
    docking_seed_start: int,
) -> dict:
    active_path = targets.benchmark_input(target_id, "actives_final.ism")
    decoy_path = targets.benchmark_input(target_id, "decoys_final.ism")
    actives = parse_ism(active_path)[:active_limit]
    decoys = parse_ism(decoy_path)[:decoy_limit]
    ranking = []
    failures = []
    seed = docking_seed_start
    for label, compounds in ((1, actives), (0, decoys)):
        for name, smiles in compounds:
            job = {
                "id": uuid.uuid4().hex,
                "name": name,
                "smiles": smiles,
                "target_id": target_id,
                "conformer_seed": conformer_seed,
                "docking_seed": seed,
                "docking_runs": docking_runs,
            }
            seed += 1
            try:
                result = worker.execute(job)
            except Exception as exc:
                failures.append({
                    "name": name,
                    "label": label,
                    "error": str(exc) or type(exc).__name__,
                })
            else:
                ranking.append({
                    "name": name,
                    "label": label,
                    "score": result["score"],
                    "job_id": job["id"],
                })
    labels = [row["label"] for row in ranking]
    scores = [row["score"] for row in ranking]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "target_id": target_id,
        "protocol": {
            "active_limit": active_limit,
            "decoy_limit": decoy_limit,
            "docking_runs": docking_runs,
            "conformer_seed": conformer_seed,
        },
        "ranking": ranking,
        "failures": failures,
        "metrics": calculate(labels, scores),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default="egfr")
    parser.add_argument("--active-limit", type=int, default=10)
    parser.add_argument("--decoy-limit", type=int, default=50)
    parser.add_argument("--docking-runs", type=int, default=3)
    parser.add_argument("--conformer-seed", type=int, default=42)
    parser.add_argument("--docking-seed-start", type=int, default=1797983557)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/dude-screening"))
    args = parser.parse_args()
    if args.active_limit < 1 or args.decoy_limit < 1:
        parser.error("active and decoy limits must be positive")
    os.environ.setdefault("OPENMM_CPU_THREADS", "1")
    report = run_screening(
        args.target,
        args.active_limit,
        args.decoy_limit,
        args.docking_runs,
        args.conformer_seed,
        args.docking_seed_start,
    )
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    top = sorted(report["ranking"], key=lambda row: row["score"])[:10]
    top_active_count = sum(row["label"] == 1 for row in top)
    metrics = report["metrics"]
    text = "\n".join([
        "# EGFR DUD-E Bounded Screening Benchmark",
        "",
        "Experimental benchmark: these results do not establish clinical or "
        "experimental binding validity.",
        "",
        "## Protocol",
        "",
        "- Target: EGFR (DUD-E)",
        "- Active compounds: 10",
        "- Decoy compounds: 50",
        "- rDock poses per compound: 1",
        "- Conformer seed: 42",
        "- Lower rDock scores are ranked first",
        "",
        "## Outcome",
        "",
        f"- Successfully ranked: {len(report['ranking'])}/60",
        f"- Failed compounds: {len(report['failures'])}",
        f"- ROC-AUC: {metrics['roc_auc']:.3f}",
        f"- EF1%: {metrics['enrichment_factor_1pct']:.3f}",
        f"- EF5%: {metrics['enrichment_factor_5pct']:.3f}",
        f"- BEDROC: {metrics['bedroc']:.3f}",
        f"- Actives among top 10: {top_active_count}/10",
        "",
        "## Top 10",
        "",
        *[
            f"- {row['name']}: score {row['score']:.4f}, "
            f"{'active' if row['label'] == 1 else 'decoy'}"
            for row in top
        ],
        "",
        "## Limitations",
        "",
        "- The sample is small: 10 actives and 50 decoys.",
        "- One pose per compound is not a statistically robust screening run.",
        "- DUD-E decoys are generated candidates, not proven inactive compounds.",
        "- Receptor and ligand preparation require expert scientific review.",
        "- These metrics are retrospective and do not establish binding or clinical efficacy.",
        "",
    ])
    (args.output / "report.md").write_text(text, encoding="utf-8")
    print(json.dumps(report["metrics"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
