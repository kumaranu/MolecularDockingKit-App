from app import jobs


class SQLiteAccountRepository:
    def daily_job_quota(self) -> dict[str, int | str]:
        return jobs.account_daily_job_quota()

    def dashboard(self) -> dict:
        return jobs.account_dashboard()

    def save_comparison(self, result: dict) -> str:
        return jobs.save_comparison(result)

    def get_comparison(self, comparison_id: str) -> dict | None:
        return jobs.get_comparison(comparison_id)

    def get_docking_job(self, job_id: str) -> dict | None:
        return jobs.get_job(job_id)

    def get_md_run(self, run_id: str) -> dict | None:
        return jobs.get_md_run(run_id)

    def get_project_compounds(self, project_id: str) -> dict | None:
        project = jobs.get_project(project_id)
        if project is None or project["compounds"] is None:
            return None
        return {"compounds": project["compounds"]}

    def get_custom_target(self, target_id: str) -> dict | None:
        return jobs.get_custom_target(target_id)

    def delete(self, kind: str, identifier: str) -> bool:
        return jobs.delete_account_record(kind, identifier)
