"""Allowlisted research targets and on-demand public benchmark inputs."""

import os
import tempfile
from pathlib import Path
from urllib.request import urlopen

from app import benchmark_cases, jobs
from app.adapters.sqlite_target_repository import SQLiteTargetRepository
from app.use_cases import targets as target_use_cases

DEFAULT_TARGET = "3sxr"
MAX_INPUT_BYTES = 5 * 1024 * 1024
target_repository = SQLiteTargetRepository()


def custom_target_info(target: dict) -> dict[str, str]:
    return {
        "id": target["id"], "name": target["name"], "pdb": "Custom",
        "category": "Custom", "structure_url": "", "kind": "custom",
        "receptor_format": target["receptor_format"], "ligand_format": target["ligand_format"],
        "chain": target["chain"] or "",
    }


def get_target(target_id: str) -> dict[str, str] | None:
    if target_id == DEFAULT_TARGET:
        return {
            "id": DEFAULT_TARGET, "name": "BMX kinase", "pdb": "3SXR",
            "category": "Kinase", "structure_url": "https://www.rcsb.org/structure/3SXR",
        }
    if target_id.startswith("custom-"):
        target = target_use_cases.get_target(target_repository, target_id)
        return custom_target_info(target) if target else None
    return next((case for case in benchmark_cases.list_cases() if case["id"] == target_id), None)


def list_targets(*, include_custom: bool = False) -> list[dict[str, str]]:
    default = get_target(DEFAULT_TARGET)
    if default is None:
        raise RuntimeError("Default target is unavailable.")
    custom = [
        custom_target_info(target)
        for target in target_use_cases.list_targets(target_repository)
    ] if include_custom else []
    return [default, *benchmark_cases.list_cases(), *custom]


def benchmark_input(target_id: str, filename: str) -> Path:
    if target_id == DEFAULT_TARGET or get_target(target_id) is None:
        raise ValueError("Unknown benchmark target.")
    if filename not in {
        "receptor.pdb",
        "crystal_ligand.mol2",
        "actives_final.ism",
        "decoys_final.ism",
        "reference.sdf",
    }:
        raise ValueError("Unknown benchmark input.")
    if filename == "reference.sdf" and target_id != "aa2ar":
        raise ValueError("No replacement reference ligand is configured for this target.")
    directory = jobs.data_dir() / "target-inputs" / target_id
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    destination = directory / filename
    if destination.is_file():
        return destination
    url = (
        "https://models.rcsb.org/v1/3EML/ligand?auth_asym_id=A&auth_seq_id=401&encoding=sdf"
        if filename == "reference.sdf"
        else f"https://dude.docking.org/targets/{target_id}/{filename}"
    )
    with urlopen(url, timeout=30) as response:
        data = response.read(MAX_INPUT_BYTES + 1)
    if not data or len(data) > MAX_INPUT_BYTES:
        raise ValueError(f"Invalid or oversized benchmark input: {filename}.")
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.flush()
            os.replace(temp_path, destination)
        finally:
            temp_path.unlink(missing_ok=True)
    return destination
