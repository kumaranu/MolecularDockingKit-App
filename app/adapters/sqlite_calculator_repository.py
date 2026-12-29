from app import jobs


class SQLiteCalculatorRepository:
    def create(self, project_id: str, name: str, geometry_xyz: str, config: dict) -> str:
        return jobs.create_calculator_run(project_id, name, geometry_xyz, config)

    def list(self, project_id: str) -> list[dict]:
        return jobs.list_calculator_runs(project_id)

    def get(self, run_id: str) -> dict | None:
        return jobs.get_calculator_run(run_id)

    def get_full(self, run_id: str) -> dict | None:
        return jobs.get_calculator_run_full(run_id)

    def claim(self) -> dict | None:
        return jobs.claim_calculator_run()

    def finish(self, run_id: str, *, result: dict | None = None, error: str | None = None) -> None:
        jobs.finish_calculator_run(run_id, result=result, error=error)

    def fail_interrupted(self) -> None:
        jobs.fail_interrupted_calculator_runs()
