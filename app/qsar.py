"""Research-only custom QSAR dataset validation and reporting."""

from __future__ import annotations

import csv
import hashlib
import math
from pathlib import Path

from rdkit import Chem


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_dataset(
    path: Path,
    smiles_column: str = "smiles",
    label_column: str = "label",
) -> dict:
    if not path.is_file():
        raise ValueError("Dataset file does not exist.")
    delimiter = "\t" if path.suffix.lower() in {".tsv", ".txt"} else ","
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError("Dataset has no header.")
        missing = [
            name for name in (smiles_column, label_column)
            if name not in reader.fieldnames
        ]
        if missing:
            raise ValueError(
                f"Dataset missing required column(s): {', '.join(missing)}."
            )
        rows = list(reader)
    parsed = []
    failures = []
    labels = []
    smiles_set = set()
    duplicate_count = 0
    for index, row in enumerate(rows, start=2):
        smiles = (row.get(smiles_column) or "").strip()
        mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            failures.append({"row": index, "reason": "invalid SMILES"})
            continue
        canonical = Chem.MolToSmiles(mol)
        if canonical in smiles_set:
            duplicate_count += 1
        smiles_set.add(canonical)
        raw_label = (row.get(label_column) or "").strip()
        try:
            label = float(raw_label)
        except ValueError:
            failures.append({"row": index, "reason": "invalid numeric label"})
            continue
        if not math.isfinite(label):
            failures.append({"row": index, "reason": "non-finite label"})
            continue
        labels.append(label)
        parsed.append({
            "row": index,
            "canonical_smiles": canonical,
            "label": label,
        })
    unique_labels = sorted(set(labels))
    task_type = (
        "classification"
        if len(unique_labels) <= 20
        and all(label in {0.0, 1.0} for label in unique_labels)
        else "regression"
    )
    label_counts = {
        str(label): labels.count(label)
        for label in unique_labels
    }
    return {
        "status": "ready" if parsed and not failures else "needs_review",
        "sha256": sha256_file(path),
        "row_count": len(rows),
        "parsed_count": len(parsed),
        "failure_count": len(failures),
        "unique_smiles_count": len(smiles_set),
        "duplicate_canonical_smiles_count": duplicate_count,
        "task_type": task_type,
        "label_counts": label_counts,
        "failures": failures,
        "limitations": [
            "Dataset validation does not establish model quality or applicability.",
            "Use independent, leakage-controlled splits and expert review.",
            "QSAR predictions are research estimates, not measured activity.",
        ],
    }
