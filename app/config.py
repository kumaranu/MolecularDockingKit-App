from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RuntimeSettings:
    local_account: bool
    enable_local_jobs: bool
    enable_admet: bool
    enable_fep: bool
    require_verified_email: bool
    public_origin: str | None
    account_secret: str
    data_dir: Path
    account_data_dir: Path
    mace_model: Path
    job_timeout_seconds: int | None
    job_cpu_seconds: int | None
    job_max_rss_mb: int | None
    job_max_output_mb: int | None

    @classmethod
    def from_environment(cls, root: Path) -> "RuntimeSettings":
        def enabled(name: str) -> bool:
            return os.environ.get(name) == "1"

        def positive_integer(name: str) -> int | None:
            value = os.environ.get(name)
            if value is None:
                return None
            if not value.isascii() or not value.isdecimal() or int(value) < 1:
                raise RuntimeError(f"{name} must be a positive integer.")
            return int(value)

        public_origin = os.environ.get("MDK_PUBLIC_ORIGIN")
        local_account = enabled("MDK_LOCAL_ACCOUNT")

        mace_model = Path(
            os.environ.get("MDK_MACE_MODEL", str(root / "models" / "MACE_model_cpu_double.model"))
        ).resolve()
        data_dir = Path(os.environ.get("MDK_DATA_DIR", str(root / "var"))).resolve()
        account_data_dir = Path(
            os.environ.get("MDK_ACCOUNT_DATA_DIR", str(root / "var-account"))
        ).resolve()
        if account_data_dir == data_dir or account_data_dir in data_dir.parents or data_dir in account_data_dir.parents:
            raise RuntimeError("Account data directory must be separate from the local workspace.")

        return cls(
            local_account=local_account,
            enable_local_jobs=enabled("MDK_ENABLE_LOCAL_JOBS"),
            enable_admet=enabled("MDK_ENABLE_ADMET"),
            enable_fep=enabled("MDK_ENABLE_FEP"),
            require_verified_email=enabled("MDK_REQUIRE_VERIFIED_EMAIL"),
            public_origin=public_origin,
            account_secret=os.environ.get("MDK_ACCOUNT_SECRET", ""),
            data_dir=data_dir,
            account_data_dir=account_data_dir,
            mace_model=mace_model,
            job_timeout_seconds=positive_integer("MDK_JOB_TIMEOUT_SECONDS"),
            job_cpu_seconds=positive_integer("MDK_JOB_CPU_SECONDS"),
            job_max_rss_mb=positive_integer("MDK_JOB_MAX_RSS_MB"),
            job_max_output_mb=positive_integer("MDK_JOB_MAX_OUTPUT_MB"),
        )
