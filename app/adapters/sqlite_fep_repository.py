from app import jobs


class SQLiteFEPRepository:
    def create(self, project_id: str, name: str, kind: str, payload: dict, *,
               plan_id: str | None = None, leg_index: int | None = None) -> str:
        return jobs.create_fep_task(
            project_id, name, kind, payload, plan_id=plan_id, leg_index=leg_index
        )

    def list(self, project_id: str) -> list[dict]:
        return jobs.list_fep_tasks(project_id)

    def get(self, task_id: str, *, include_payload: bool = False) -> dict | None:
        return jobs.get_fep_task(task_id, include_payload=include_payload)

    def claim(self) -> dict | None:
        return jobs.claim_fep_task()

    def finish(self, task_id: str, *, result: dict | None = None, error: str | None = None) -> None:
        jobs.finish_fep_task(task_id, result=result, error=error)

    def fail_interrupted(self) -> None:
        jobs.fail_interrupted_fep_tasks()

    def delete(self, task_id: str) -> bool:
        return jobs.delete_account_record("fep-tasks", task_id)
