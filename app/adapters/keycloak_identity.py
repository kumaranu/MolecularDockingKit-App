from __future__ import annotations

import hashlib

from app import jobs


class KeycloakIdentity:
    def claim_owner(self, subject: str) -> bool:
        from app import auth
        return auth.claim_owner(subject)

    def workspace_for_subject(self, subject: str) -> str:
        return "owner" if self.claim_owner(subject) else hashlib.sha256(subject.encode()).hexdigest()

    def ensure_workspace(self, workspace: str) -> None:
        jobs.account_workspace_dir(workspace).mkdir(mode=0o700, parents=True, exist_ok=True)
