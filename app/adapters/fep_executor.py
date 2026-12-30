class OpenFEFEPExecutor:
    def execute(self, task: dict) -> dict:
        from app import fep

        return fep.execute(task)
