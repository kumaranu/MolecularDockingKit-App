from app.ports import FEPTaskRepository


def submit_fep(repository: FEPTaskRepository, project_id: str, name: str, kind: str, payload: dict, *,
               plan_id: str | None = None, leg_index: int | None = None) -> str:
    return repository.create(
        project_id, name, kind, payload, plan_id=plan_id, leg_index=leg_index
    )


def list_fep_tasks(repository: FEPTaskRepository, project_id: str) -> list[dict]:
    return repository.list(project_id)


def get_fep_task(repository: FEPTaskRepository, task_id: str, *, include_payload: bool = False) -> dict | None:
    return repository.get(task_id, include_payload=include_payload)
