from app.ports import MEPRunRepository


def submit_mep(repository: MEPRunRepository, project_id: str, name: str, reactant_xyz: str,
               product_xyz: str, config: dict) -> str:
    return repository.create(project_id, name, reactant_xyz, product_xyz, config)


def list_mep_runs(repository: MEPRunRepository, project_id: str) -> list[dict]:
    return repository.list(project_id)


def get_mep_run(repository: MEPRunRepository, run_id: str) -> dict | None:
    return repository.get(run_id)


def get_full_mep_run(repository: MEPRunRepository, run_id: str) -> dict | None:
    return repository.get_full(run_id)
