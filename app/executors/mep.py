def execute_mep(run: dict) -> dict:
    from app import worker

    return worker._execute_mep(run)
