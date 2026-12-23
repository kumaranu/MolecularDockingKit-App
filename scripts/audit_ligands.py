#!/usr/bin/env python3
"""Audit ligand SMILES lists before docking."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from rdkit import Chem
from rdkit.Chem import Lipinski


def audit_ligands(smiles_lines: list[str]) -> dict:
    molecules = []
    failures = []
    disconnected = 0
    for index, line in enumerate(smiles_lines, start=1):
        line = line.strip()
        if not line:
            continue
        fields = line.split()
        smiles = fields[0]
        name = fields[2] if len(fields) > 2 else fields[1] if len(fields) > 1 else f"ligand-{index}"
        mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            failures.append({"line": index, "name": name, "reason": "invalid SMILES"})
            continue
        if len(Chem.GetMolFrags(mol)) > 1:
            disconnected += 1
        molecules.append({
            "name": name,
            "smiles": smiles,
            "inchi_key": Chem.MolToInchiKey(mol),
            "heavy_atom_count": mol.GetNumHeavyAtoms(),
            "hbd": Lipinski.NumHDonors(mol),
            "hba": Lipinski.NumHAcceptors(mol),
            "rotatable_bonds": Lipinski.NumRotatableBonds(mol),
            "disconnected": len(Chem.GetMolFrags(mol)) > 1,
        })
    unique_keys = {mol["inchi_key"] for mol in molecules}
    return {
        "parsed_count": len(molecules),
        "failed_count": len(failures),
        "duplicate_inchi_key_count": len(molecules) - len(unique_keys),
        "disconnected_count": disconnected,
        "molecules": molecules,
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/ligand-audit"))
    args = parser.parse_args()
    report = audit_ligands(args.input.read_text(encoding="utf-8").splitlines())
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "report.json").write_text(
        json.dumps(report, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "parsed_count": report["parsed_count"],
        "failed_count": report["failed_count"],
        "duplicate_inchi_key_count": report["duplicate_inchi_key_count"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
