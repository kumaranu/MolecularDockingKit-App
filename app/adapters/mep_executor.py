class ASEMEPExecutor:
    def execute(self, run: dict) -> dict:
        from app import worker
        return worker._execute_mep(run)
