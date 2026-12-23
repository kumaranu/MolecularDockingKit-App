#!/usr/bin/env python3
"""Run a repeatable 3SXR/1N1 redocking pilot."""

from __future__ import annotations

import argparse
from importlib.metadata import PackageNotFoundError, version
import json
import os
import shutil
import statistics
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import worker


DASATINIB_SMILES = (
    "Cc1nc(Nc2ncc(C(=O)Nc3c(C)cccc3Cl)s2)"
    "cc(N2CCN(CCO)CC2)n1"
)


def summarize(runs: list[dict]) -> dict:
    completed = [run for run in runs if run["status"] == "completed"]
    rmsds = [
        run["result"]["redocking"]["heavy_atom_rmsd_angstrom"]
        for run in completed
        if "redocking" in run["result"]
    ]
    return {
        "run_count": len(runs),
        "completed_count": len(completed),
        "failed_count": len(runs) - len(completed),
        "redocking_rmsd_count": len(rmsds),
        "mean_heavy_atom_rmsd_angstrom": (
            sum(rmsds) / len(rmsds) if rmsds else None
        ),
        "median_heavy_atom_rmsd_angstrom": (
            statistics.median(rmsds) if rmsds else None
        ),
        "minimum_heavy_atom_rmsd_angstrom": min(rmsds) if rmsds else None,
        "maximum_heavy_atom_rmsd_angstrom": max(rmsds) if rmsds else None,
        "success_threshold_angstrom": 2.0,
        "successful_redocking_count": sum(rmsd <= 2.0 for rmsd in rmsds),
        "success_rate": sum(rmsd <= 2.0 for rmsd in rmsds) / len(rmsds) if rmsds else None,
    }


def tool_version(command: list[str], match: str | None = None) -> str:
    executable = shutil.which(command[0])
    if not executable:
        return "not available"
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
    )
    output = (completed.stdout + "\n" + completed.stderr).strip()
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if match:
        return next((line for line in lines if match.lower() in line.lower()), "not recorded")
    return next(iter(lines), "not recorded")


def package_version(package: str) -> str:
    try:
        return version(package)
    except PackageNotFoundError:
        return "not recorded"


def run_pilot(repeats: int, conformer_seed: int, docking_seed_start: int) -> dict:
    runs = []
    for index in range(repeats):
        job = {
            "id": uuid.uuid4().hex,
            "name": f"3SXR dasatinib redocking run {index + 1}",
            "smiles": DASATINIB_SMILES,
            "target_id": "3sxr",
            "conformer_seed": conformer_seed,
            "docking_seed": docking_seed_start + index,
        }
        try:
            result = worker.execute(job)
        except Exception as exc:
            runs.append({
                "status": "failed",
                "run": index + 1,
                "job_id": job["id"],
                "error": str(exc) or type(exc).__name__,
            })
        else:
            runs.append({
                "status": "completed",
                "run": index + 1,
                "job_id": job["id"],
                "result": result,
            })
    return {
        "protocol": {
            "target": "BMX kinase",
            "pdb": "3SXR",
            "chain": "A",
            "experimental_ligand": "dasatinib",
            "ligand_residue": "1N1",
            "smiles": DASATINIB_SMILES,
            "conformer_seed": conformer_seed,
            "docking_seed_range": [
                docking_seed_start,
                docking_seed_start + repeats - 1,
            ],
            "docking_runs_per_job": 1,
            "rmsd_method": (
                "symmetry-aware RDKit heavy-atom CalcRMS in the receptor "
                "coordinate frame; no alignment"
            ),
            "cavity_definition": "Experimental 1N1 ligand; not blind",
            "success_threshold_heavy_atom_rmsd_angstrom": 2.0,
            "environment": {
                "rdkit": __import__("rdkit").rdBase.rdkitVersion,
                "openmm": package_version("openmm"),
                "pdbfixer": package_version("pdbfixer"),
                "openbabel": tool_version(["obabel", "--version"]),
                "rdock": tool_version(["rbdock", "--help"], "Executable:"),
            },
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": summarize(runs),
        "runs": runs,
    }


def write_report(report: dict, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(
        json.dumps(report, indent=2) + "\n",
        encoding="utf-8",
    )
    summary = report["summary"]
    mean = summary["mean_heavy_atom_rmsd_angstrom"]
    mean_text = f"{mean:.2f} Å" if mean is not None else "not available"
    median = summary["median_heavy_atom_rmsd_angstrom"]
    median_text = f"{median:.2f} Å" if median is not None else "not available"
    success_text = (
        f"{summary['successful_redocking_count']}/{summary['redocking_rmsd_count']}"
        if summary["redocking_rmsd_count"]
        else "not available"
    )
    rmsd_lines = []
    for run in report["runs"]:
        if run["status"] == "completed" and "redocking" in run["result"]:
            rmsd = run["result"]["redocking"]["heavy_atom_rmsd_angstrom"]
            score = run["result"]["score"]
            rmsd_lines.append(
                f"- Run {run['run']}: heavy-atom RMSD {rmsd:.2f} Å, "
                f"rDock score {score:.4f}"
            )
        elif run["status"] == "completed":
            rmsd_lines.append(
                f"- Run {run['run']}: pose produced, RMSD unavailable"
            )
        else:
            rmsd_lines.append(f"- Run {run['run']}: failed ({run['error']})")
    text = "\n".join([
        "# 3SXR/1N1 Redocking Pilot",
        "",
        "Experimental report: this is a redocking pilot, not validation of "
        "screening accuracy.",
        "",
        "## Protocol",
        "",
        "- Target: BMX kinase (RCSB 3SXR), chain A",
        "- Experimental ligand: dasatinib (1N1)",
        f"- Conformer seed: {report['protocol']['conformer_seed']}",
        "- Docking seeds: "
        f"{report['protocol']['docking_seed_range'][0]}-"
        f"{report['protocol']['docking_seed_range'][1]}",
        "- One rDock pose per run",
        "- RMSD: symmetry-aware heavy-atom RDKit `CalcRMS` in the receptor "
        "frame, no alignment",
        "- The 1N1 ligand defined the cavity, so this was not blind",
        "- Success threshold: heavy-atom RMSD <= 2.0 Å",
        "",
        "## Outcome",
        "",
        f"- Completed: {summary['completed_count']}/{summary['run_count']}",
        f"- RMSD available: {summary['redocking_rmsd_count']}",
        f"- Mean heavy-atom RMSD: {mean_text}",
        f"- Median heavy-atom RMSD: {median_text}",
        f"- Successes at <= 2.0 Å: {success_text}",
        "",
        "## Runs",
        "",
        *rmsd_lines,
        "",
        "## Limitations",
        "",
        "- One- and three-run poses do not establish screening accuracy.",
        "- RMSD depends on ligand preparation and graph matching.",
        "- Preparation and docking warnings need scientific review.",
        "- Reported rDock seeds, tool versions, and input hashes are in "
        "`report.json`.",
        "",
    ])
    (output / "report.md").write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--conformer-seed", type=int, default=42)
    parser.add_argument("--docking-seed-start", type=int, default=1797983557)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("benchmarks/3sxr-redocking-pilot"),
    )
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    os.environ.setdefault("OPENMM_CPU_THREADS", "1")
    report = run_pilot(
        args.repeats,
        args.conformer_seed,
        args.docking_seed_start,
    )
    write_report(report, args.output)
    print(json.dumps(report["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
