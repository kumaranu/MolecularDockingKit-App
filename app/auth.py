"""Opt-in account sign-in through Keycloak."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import sqlite3
import time
from pathlib import Path

import httpx
from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.background import BackgroundTask

from app import account_export, jobs
from app.adapters.keycloak_identity import KeycloakIdentity
from app.adapters.sqlite_project_repository import SQLiteProjectRepository
from app.config import RuntimeSettings
from app.adapters.sqlite_account_repository import SQLiteAccountRepository
from app.adapters.account_export import AccountExportAdapter
from app.use_cases import account as account_use_cases

ROOT = Path(__file__).resolve().parent.parent
ORIGIN = "http://127.0.0.1:18764"
ISSUER = "http://127.0.0.1:8081/realms/mdk-local"
CLIENT_ID = "mdk-local"
logger = logging.getLogger(__name__)


def account_mode() -> bool:
    enabled = RuntimeSettings.from_environment(ROOT).local_account
    if "MDK_PUBLIC_ORIGIN" in os.environ and not enabled:
        raise RuntimeError("MDK_PUBLIC_ORIGIN requires MDK_LOCAL_ACCOUNT=1.")
    return enabled


def claim_owner(subject: str) -> bool:
    directory = jobs.account_data_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    owner_path = directory / "account.sqlite3"
    if not owner_path.exists() and (directory / "jobs.sqlite3").exists():
        raise RuntimeError("Account data directory already contains unassigned local jobs.")
    with sqlite3.connect(owner_path, timeout=30) as db:
        db.execute("CREATE TABLE IF NOT EXISTS owner (singleton INTEGER PRIMARY KEY CHECK (singleton = 1), subject TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO owner VALUES (1, ?)", (subject,))
        row = db.execute("SELECT subject FROM owner WHERE singleton = 1").fetchone()
    return row is not None and row[0] == subject


class AccountGuard(BaseHTTPMiddleware):
    def __init__(self, app, *, origin: str, public: bool):
        super().__init__(app)
        self.origin = origin
        self.public = public

    async def dispatch(self, request: Request, call_next):
        if self.public and request.url.scheme != "https":
            return JSONResponse({"detail": "HTTPS is required."}, status_code=403)
        if not self.public and (request.client is None or request.client.host not in {"127.0.0.1", "::1"}):
            return JSONResponse({"detail": "Account mode is for localhost only."}, status_code=403)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if (self.public and origin != self.origin) or (origin is not None and origin != self.origin):
                return JSONResponse({"detail": "Invalid request origin."}, status_code=403)
        if request.url.path.startswith("/api/") and request.url.path != "/api/auth/session":
            user = request.session.get("user")
            if not user or not user.get("workspace") or user["expires"] <= time.time():
                request.session.clear()
                return JSONResponse({"detail": "Sign in to use the account workspace."}, status_code=401)
            with jobs.account_workspace(user["workspace"]):
                return await call_next(request)
        return await call_next(request)


def configure_account(app: FastAPI) -> None:
    account_repository = SQLiteAccountRepository()
    account_export_port = AccountExportAdapter()
    public_origin = os.environ.get("MDK_PUBLIC_ORIGIN")
    public = public_origin is not None
    origin = ORIGIN
    issuer = ISSUER
    allowed_host = "127.0.0.1"
    if public_origin is not None:
        match = re.fullmatch(r"https://([a-z0-9]+(?:[.-][a-z0-9]+)*)(?::([1-9][0-9]{0,4}))?", public_origin)
        if not match or (match.group(2) and (int(match.group(2)) > 65535 or match.group(2) == "443")):
            raise RuntimeError("MDK_PUBLIC_ORIGIN must be a canonical HTTPS origin without a path.")
        origin = public_origin
        issuer = f"{origin}/realms/mdk-local"
        allowed_host = match.group(1)
    secret = os.environ.get("MDK_ACCOUNT_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("Set MDK_ACCOUNT_SECRET to a random value of at least 32 characters.")
    require_verified = os.environ.get("MDK_REQUIRE_VERIFIED_EMAIL", "0")
    if require_verified not in {"0", "1"}:
        raise RuntimeError("MDK_REQUIRE_VERIFIED_EMAIL must be 0 or 1.")
    unavailable_detail = (
        "Identity service unavailable. Please try again."
        if public else "Local identity server unavailable. Start Keycloak and try again."
    )
    jobs.account_data_dir()
    oauth = OAuth()
    oauth.register(
        name="keycloak",
        client_id=CLIENT_ID,
        server_metadata_url=f"{issuer}/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
    )

    @app.get("/auth/login")
    async def login(request: Request):
        try:
            return await oauth.keycloak.authorize_redirect(request, f"{origin}/auth/callback")
        except httpx.RequestError:
            return JSONResponse({"detail": unavailable_detail}, status_code=503)

    @app.get("/auth/callback")
    async def callback(request: Request):
        try:
            token = await oauth.keycloak.authorize_access_token(request)
        except OAuthError:
            request.session.clear()
            return JSONResponse({"detail": "Sign-in failed. Try again."}, status_code=400)
        except httpx.RequestError:
            request.session.clear()
            return JSONResponse({"detail": unavailable_detail}, status_code=503)
        user = token.get("userinfo")
        if not user or not isinstance(user.get("sub"), str) or not user["sub"] or not user.get("exp"):
            request.session.clear()
            return JSONResponse({"detail": "The identity provider returned an invalid identity."}, status_code=400)
        if require_verified == "1" and (
            not isinstance(user.get("email"), str)
            or not user["email"].strip()
            or user.get("email_verified") is not True
        ):
            request.session.clear()
            return JSONResponse({"detail": "A verified email address is required to sign in."}, status_code=403)
        identity = KeycloakIdentity()
        workspace = identity.workspace_for_subject(user["sub"])
        identity.ensure_workspace(workspace)
        request.session.clear()
        request.session["user"] = {
            "name": user.get("name") or user.get("email") or "Account",
            "expires": user["exp"],
            "workspace": workspace,
        }
        return RedirectResponse(origin, status_code=303)

    @app.get("/api/auth/session")
    async def session(request: Request):
        user = request.session.get("user")
        if not user or not user.get("workspace") or user["expires"] <= time.time():
            return {"authenticated": False}
        return {"authenticated": True, "name": user["name"]}

    @app.get("/api/account/job-quota")
    def job_quota(response: Response) -> dict[str, int | str]:
        response.headers["Cache-Control"] = "no-store"
        return account_use_cases.daily_job_quota(account_repository)

    @app.get("/api/account/dashboard")
    def dashboard(response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        return account_use_cases.account_dashboard(account_repository)

    @app.get("/api/account/export")
    def account_export_archive() -> StreamingResponse:
        try:
            export = account_use_cases.create_export(account_export_port)
        except account_export.ExportInProgress as exc:
            raise HTTPException(409, str(exc)) from exc
        return StreamingResponse(
            export.stream(),
            media_type="application/zip",
            background=BackgroundTask(export.close),
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": 'attachment; filename="molecular-investigation-account.zip"',
            },
        )

    @app.delete("/api/account/{kind}/{identifier}", status_code=204)
    def delete_account_data(kind: str, identifier: str) -> Response:
        if kind not in {"comparisons", "docking-jobs", "md-runs", "fep-tasks", "targets", "projects", "project-compounds"}:
            raise HTTPException(404, "Account item not found.")
        try:
            deleted = account_use_cases.delete_account_item(account_repository, kind, identifier)
        except jobs.AccountDataConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except (OSError, RuntimeError):
            logger.exception("Could not delete account data")
            raise HTTPException(
                500, "Could not delete account data. Some job files may already have been deleted; try again or contact an administrator."
            ) from None
        if not deleted:
            raise HTTPException(404, "Account item not found.")
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @app.get("/api/account/comparisons/{comparison_id}")
    def comparison(comparison_id: str, response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        result = account_use_cases.get_comparison(account_repository, comparison_id)
        if result is None:
            raise HTTPException(404, "Comparison not found.")
        return result

    @app.get("/api/account/docking-jobs/{job_id}")
    def account_job(job_id: str, response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        job = account_use_cases.get_docking_job(account_repository, job_id)
        if job is None:
            raise HTTPException(404, "Docking job not found.")
        return job

    @app.get("/api/account/md-runs/{run_id}")
    def account_md_run(run_id: str, response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        run = account_use_cases.get_md_run(account_repository, run_id)
        if run is None:
            raise HTTPException(404, "MD run not found.")
        return run

    @app.get("/api/account/projects/{project_id}/compounds")
    def account_project_compounds(project_id: str, response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        result = account_use_cases.get_project_compounds(account_repository, project_id)
        if result is None:
            raise HTTPException(404, "Saved project compounds not found.")
        return result

    @app.get("/api/account/targets/{target_id}/{kind}")
    def account_target_input(target_id: str, kind: str) -> PlainTextResponse:
        if kind not in {"receptor", "ligand"}:
            raise HTTPException(404, "Target input not found.")
        target = account_use_cases.get_custom_target(account_repository, target_id)
        if target is None:
            raise HTTPException(404, "Target input not found.")
        return PlainTextResponse(target[kind], headers={"Cache-Control": "no-store"})

    @app.get("/auth/account")
    async def account(request: Request):
        user = request.session.get("user")
        if not user or not user.get("workspace") or user["expires"] <= time.time():
            return RedirectResponse(origin, status_code=303)
        return FileResponse(ROOT / "static" / "account.html", headers={"Cache-Control": "no-store"})

    @app.get("/auth/profile")
    async def profile():
        return RedirectResponse(f"{issuer}/account/", status_code=303)

    @app.post("/auth/logout")
    async def logout(request: Request):
        request.session.clear()
        return RedirectResponse(
            f"{issuer}/protocol/openid-connect/logout?client_id={CLIENT_ID}&post_logout_redirect_uri={origin}%2F",
            status_code=303,
        )

    @app.get("/", include_in_schema=False)
    async def account_index(request: Request):
        user = request.session.get("user")
        page = "index.html" if user and user.get("workspace") and user["expires"] > time.time() else "login.html"
        return FileResponse(ROOT / "static" / page)

    app.add_middleware(AccountGuard, origin=origin, public=public)
    app.add_middleware(SessionMiddleware, secret_key=secret, same_site="lax", max_age=3600, https_only=public)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[allowed_host])
