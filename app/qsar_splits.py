"""Research-only QSAR split planning."""

from __future__ import annotations

import hashlib
import math
import random

from rdkit import Chem
from rdkit.Chem.Scaffolds import MurckoScaffold


def canonical_smiles(smiles: str) -> str:
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError("Invalid SMILES.")
    return Chem.MolToSmiles(mol)


def murcko_smiles(smiles: str) -> str:
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError("Invalid SMILES.")
    scaffold = MurckoScaffold.GetScaffoldForMol(mol)
    return Chem.MolToSmiles(scaffold) if scaffold.GetNumAtoms() else ""


def random_split(
    smiles_values: list[str],
    test_fraction: float,
    seed: int,
) -> dict:
    if not 0.0 < test_fraction < 1.0:
        raise ValueError("test_fraction must be between 0 and 1.")
    indexed = list(range(len(smiles_values)))
    random.Random(seed).shuffle(indexed)
    test_size = max(1, math.ceil(len(indexed) * test_fraction))
    test = indexed[:test_size]
    train = indexed[test_size:]
    return {
        "train_indices": train,
        "test_indices": test,
        "train_count": len(train),
        "test_count": len(test),
        "seed": seed,
        "method": "random",
    }


def scaffold_split(
    smiles_values: list[str],
    test_fraction: float,
    seed: int,
) -> dict:
    if not 0.0 < test_fraction < 1.0:
        raise ValueError("test_fraction must be between 0 and 1.")
    groups: dict[str, list[int]] = {}
    for index, smiles in enumerate(smiles_values):
        scaffold = murcko_smiles(smiles)
        groups.setdefault(scaffold, []).append(index)
    ordered = sorted(
        groups.items(),
        key=lambda item: (
            -len(item[1]),
            hashlib.sha256(item[0].encode("utf-8")).hexdigest(),
        ),
    )
    test_count_target = math.ceil(len(smiles_values) * test_fraction)
    test = []
    train = []
    test_count = 0
    for _, indices in ordered:
        if test_count < test_count_target:
            test.extend(indices)
            test_count += len(indices)
        else:
            train.extend(indices)
    for index in range(len(smiles_values)):
        if index not in test and index not in train:
            train.append(index)
    return {
        "train_indices": sorted(train),
        "test_indices": sorted(test),
        "train_count": len(train),
        "test_count": len(test),
        "seed": seed,
        "method": "Murcko scaffold",
        "scaffold_count": len(groups),
    }
