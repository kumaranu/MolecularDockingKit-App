class ASEMEPExecutor:
    def execute(self, run: dict) -> dict:
        from app.executors.mep import execute_mep

        return execute_mep(run)
