from app.ports import AccountRepository


def daily_job_quota(repository: AccountRepository) -> dict[str, int | str]:
    return repository.daily_job_quota()


def account_dashboard(repository: AccountRepository) -> dict:
    return repository.dashboard()


def save_comparison(repository: AccountRepository, result: dict) -> str:
    return repository.save_comparison(result)


def get_comparison(repository: AccountRepository, comparison_id: str) -> dict | None:
    return repository.get_comparison(comparison_id)


def get_docking_job(repository: AccountRepository, job_id: str) -> dict | None:
    return repository.get_docking_job(job_id)


def get_md_run(repository: AccountRepository, run_id: str) -> dict | None:
    return repository.get_md_run(run_id)


def get_project_compounds(repository: AccountRepository, project_id: str) -> dict | None:
    return repository.get_project_compounds(project_id)


def get_custom_target(repository: AccountRepository, target_id: str) -> dict | None:
    return repository.get_custom_target(target_id)


def delete_account_item(repository: AccountRepository, kind: str, identifier: str) -> bool:
    return repository.delete(kind, identifier)


def create_export(export_port) -> object:
    return export_port.create()
