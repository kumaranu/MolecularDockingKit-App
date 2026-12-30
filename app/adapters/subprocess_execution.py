from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import resource

from app import jobs

def positive_resource_limit(name: str) -> int | None:
    value = os.environ.get(name)
    if value is None:
        return None
    if not value.isascii() or not value.isdecimal() or int(value) < 1:
        raise RuntimeError(f"{name} must be a positive integer.")
    return int(value)


def apply_job_resource_limits() -> None:
    cpu_seconds = positive_resource_limit("MDK_JOB_CPU_SECONDS")
    address_mb = positive_resource_limit("MDK_JOB_MAX_RSS_MB")
    output_mb = positive_resource_limit("MDK_JOB_MAX_OUTPUT_MB")
    if cpu_seconds is not None:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
    if address_mb is not None:
        resource.setrlimit(resource.RLIMIT_AS, (address_mb * 1024 * 1024, address_mb * 1024 * 1024))
    if output_mb is not None:
        resource.setrlimit(resource.RLIMIT_FSIZE, (output_mb * 1024 * 1024, output_mb * 1024 * 1024))


class SubprocessExecutionAdapter:
    def execute(self, payload: dict, workspace: str, timeout: float) -> dict:
        started_at = time.monotonic()
        with tempfile.TemporaryFile(mode="w+t", encoding="utf-8", dir=jobs.data_dir()) as result_file:
            process = subprocess.Popen(
                [sys.executable, "-m", "app.worker", "--execute-job", str(result_file.fileno())],
                stdin=subprocess.PIPE,
                text=True,
                pass_fds=(result_file.fileno(),),
                start_new_session=True,
                preexec_fn=apply_job_resource_limits,
            )
            try:
                process.communicate(
                    json.dumps({**payload, "workspace": workspace}),
                    timeout=timeout,
                )
            except BaseException:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
                raise
            result_file.seek(0)
            try:
                response = json.load(result_file)
            except json.JSONDecodeError as exc:
                raise RuntimeError(
                    f"Subprocess exited without a valid result (exit {process.returncode})."
                ) from exc
            if process.returncode != 0:
                detail = response.get("error", f"Subprocess failed (exit {process.returncode}).")
                traceback_text = response.get("traceback")
                if traceback_text:
                    detail = f"{detail}\n\nSubprocess traceback:\n{traceback_text}"
                raise RuntimeError(detail)
            if not isinstance(response.get("result"), dict):
                raise RuntimeError("Subprocess returned an invalid result.")
            result = response["result"]
            result["resource_usage"] = {
                "elapsed_seconds": round(time.monotonic() - started_at, 3),
                "timeout_seconds": timeout,
            }
            return result
