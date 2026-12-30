def execute_fep(task: dict) -> dict:
    from app import fep

    return fep.execute(task)
