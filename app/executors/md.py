def execute_md(run: dict) -> dict:
    from app import worker

    return worker.execute_md(run)
