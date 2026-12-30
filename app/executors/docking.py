def execute_docking(job: dict) -> dict:
    from app import worker

    return worker.execute(job)
