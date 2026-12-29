from app import jobs


class SQLiteMEPRepository:
    def create(self, project_id: str, name: str, reactant_xyz: str, product_xyz: str, config: dict) -> str:
        return jobs.create_mep_run(project_id, name, reactant_xyz, product_xyz, config)

    def list(self, project_id: str) -> list[dict]:
        return jobs.list_mep_runs(project_id)

    def get(self, run_id: str) -> dict | None:
        return jobs.get_mep_run(run_id)

    def get_full(self, run_id: str) -> dict | None:
        return jobs.get_mep_run_full(run_id)

    def claim(self) -> dict | None:
        return jobs.claim_mep_run()

    def finish(self, run_id: str, *, result: dict | None = None, error: str | None = None) -> None:
        jobs.finish_mep_run(run_id, result=result, error=error)

    def fail_interrupted(self) -> None:
        jobs.fail_interrupted_mep_runs()
