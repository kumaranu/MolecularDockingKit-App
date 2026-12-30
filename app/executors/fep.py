import json
import re
from pathlib import Path

from app import jobs


def _task_dir(task_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", task_id):
        raise ValueError("Invalid FEP task identifier.")
    return jobs.data_dir() / "fep-runs" / task_id


def _transformation_path(plan: dict, index: int) -> Path:
    transformations = plan["result"]["transformations"]
    if index < 0 or index >= len(transformations):
        raise ValueError("Invalid transformation index.")
    name = transformations[index]
    if not isinstance(name, str) or Path(name).name != name or not name.endswith(".json"):
        raise RuntimeError("Invalid transformation name in the FEP plan.")
    path = _task_dir(plan["id"]) / "network" / "transformations" / name
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError("The planned transformation is unavailable.")
    return path


def execute_fep(task: dict) -> dict:
    try:
        from fep_workflows import gather_results, plan_rbfe, run_leg
    except ImportError as exc:
        raise RuntimeError("FEP workflows are unavailable in the worker environment.") from exc

    directory = _task_dir(task["id"])
    directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.mkdir(mode=0o700)
    if task["kind"] == "plan":
        protein = directory / "protein.pdb"
        ligands = directory / "ligands.sdf"
        protein.write_text(task["payload"]["protein"], encoding="utf-8")
        ligands.write_text(task["payload"]["ligands"], encoding="utf-8")
        network = plan_rbfe(ligands, protein, directory / "network", repeats=task["payload"]["repeats"])
        transformations = sorted(path.name for path in (network / "transformations").glob("*.json"))
        if not transformations or len(transformations) > 200:
            raise RuntimeError("OpenFE produced an unsupported number of transformations.")
        if not (network / "ligand_network.graphml").is_file():
            raise RuntimeError("OpenFE did not produce the ligand network.")
        return {
            "transformations": transformations,
            "manifest": json.loads((network / "fep-workflows.json").read_text(encoding="utf-8")),
        }
    if task["kind"] == "leg":
        plan = jobs.get_fep_task(task["plan_id"])
        if not plan or plan["project_id"] != task["project_id"] or plan["status"] != "completed":
            raise RuntimeError("The completed FEP plan is unavailable.")
        transformation = _transformation_path(plan, task["leg_index"])
        run_leg(transformation, directory / "run")
        return {
            "transformation": transformation.name,
            "manifest": json.loads((directory / "run" / "fep-workflows.json").read_text(encoding="utf-8")),
        }
    if task["kind"] == "gather":
        runs = []
        for task_id in task["payload"]["run_ids"]:
            run = jobs.get_fep_task(task_id)
            if not run or run["status"] != "completed" or run["plan_id"] != task["plan_id"]:
                raise RuntimeError("A completed FEP leg is unavailable.")
            runs.append(_task_dir(task_id) / "run")
        gather_results(runs, directory / "ddg.tsv")
        return {"legs": len(runs)}
    raise ValueError("Invalid FEP task kind.")
