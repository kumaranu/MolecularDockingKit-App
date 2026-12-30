from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class DeploymentSettings:
    host: str
    user: str
    ssh_key: str
    app_dir: str
    public_url: str
    web_service: str
    worker_service: str

    @classmethod
    def from_environment(cls) -> "DeploymentSettings":
        host = os.environ.get("ORACLE_HOST", "170.9.27.117")
        user = os.environ.get("ORACLE_USER", "ubuntu")
        ssh_key = os.environ.get(
            "ORACLE_SSH_KEY",
            os.path.expandvars("$HOME/Downloads/ssh-key-2026-12-21.key"),
        )
        app_dir = os.environ.get("ORACLE_APP_DIR", "/home/ubuntu/molecular-docking-kit-app")
        public_url = os.environ.get("ORACLE_PUBLIC_URL", "https://moldockingkit.duckdns.org")
        return cls(
            host=host,
            user=user,
            ssh_key=ssh_key,
            app_dir=app_dir,
            public_url=public_url,
            web_service="mdk-web.service",
            worker_service="mdk-worker.service",
        )
