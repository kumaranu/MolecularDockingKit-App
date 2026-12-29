from app import jobs


class SQLiteMDRepository:
    def create(self, project_id: str, name: str, smiles: str, config: dict) -> str:
        return jobs.create_md_run(project_id, name, smiles, config)

    def list(self, project_id: str) -> list[dict]:
        return jobs.list_md_runs(project_id)

    def get(self, run_id: str) -> dict | None:
        return jobs.get_md_run(run_id)

    def get_full(self, run_id: str) -> dict | None:
        return jobs.get_md_run_full(run_id)

    def claim(self) -> dict | None:
        return jobs.claim_md_run()

    def finish(self, run_id: str, *, result: dict | None = None, error: str | None = None) -> None:
        jobs.finish_md_run(run_id, result=result, error=error)

    def fail_interrupted(self) -> None:
        jobs.fail_interrupted_md_runs()
