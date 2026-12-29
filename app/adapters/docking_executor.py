class RDockDockingExecutor:
    def execute(self, job: dict) -> dict:
        from app import worker
        return worker.execute(job)
