from app.ports import MDRunRepository


def submit_md(repository: MDRunRepository, project_id: str, name: str, smiles: str, config: dict) -> str:
    return repository.create(project_id, name, smiles, config)


def list_md_runs(repository: MDRunRepository, project_id: str) -> list[dict]:
    return repository.list(project_id)


def get_md_run(repository: MDRunRepository, run_id: str) -> dict | None:
    return repository.get(run_id)


def get_full_md_run(repository: MDRunRepository, run_id: str) -> dict | None:
    return repository.get_full(run_id)
