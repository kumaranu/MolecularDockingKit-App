from app.ports import DockingRepository


def submit_docking(repository: DockingRepository, name: str, smiles: str) -> str:
    return repository.create_job(name, smiles)


def submit_docking_batch(repository: DockingRepository, project_id: str, compounds: list[dict]) -> tuple[str, list[str]]:
    return repository.create_batch(project_id, compounds)


def list_docking_jobs(repository: DockingRepository, project_id: str) -> list[dict]:
    return repository.list(project_id)


def get_docking_job(repository: DockingRepository, job_id: str) -> dict | None:
    return repository.get(job_id)
