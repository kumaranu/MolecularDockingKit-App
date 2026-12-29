from app.ports import CalculatorRunRepository


def submit_calculator(repository: CalculatorRunRepository, project_id: str, name: str,
                      geometry_xyz: str, config: dict) -> str:
    return repository.create(project_id, name, geometry_xyz, config)


def list_calculator_runs(repository: CalculatorRunRepository, project_id: str) -> list[dict]:
    return repository.list(project_id)


def get_calculator_run(repository: CalculatorRunRepository, run_id: str) -> dict | None:
    return repository.get(run_id)


def get_full_calculator_run(repository: CalculatorRunRepository, run_id: str) -> dict | None:
    return repository.get_full(run_id)
