from app import jobs


class SQLiteDockingRepository:
    def create_job(self, name: str, smiles: str) -> str:
        return jobs.create_job(name, smiles)

    def create_batch(self, project_id: str, compounds: list[dict]) -> tuple[str, list[str]]:
        return jobs.create_jobs(project_id, compounds)

    def list(self, project_id: str) -> list[dict]:
        return jobs.list_jobs(project_id)

    def get(self, job_id: str) -> dict | None:
        return jobs.get_job(job_id)

    def claim(self) -> dict | None:
        return jobs.claim_job()

    def finish(self, job_id: str, *, result: dict | None = None, error: str | None = None) -> None:
        jobs.finish_job(job_id, result=result, error=error)

    def fail_interrupted(self) -> None:
        jobs.fail_interrupted_jobs()
