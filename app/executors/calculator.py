def execute_calculator(run: dict) -> dict:
    from app import worker

    return worker._execute_calculator(run)
