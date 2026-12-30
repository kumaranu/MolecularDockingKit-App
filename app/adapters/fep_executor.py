class OpenFEFEPExecutor:
    def execute(self, task: dict) -> dict:
        from app.executors.fep import execute_fep

        return execute_fep(task)
