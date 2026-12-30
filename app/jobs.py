"""Local-only SQLite queue for the experimental docking demo."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import stat
import uuid
from collections.abc import Generator
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path

from app import benchmark_cases
from app.domain import RunOutcome, RunStatus, validate_run_outcome

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROJECT_ID = "default"
ACCOUNT_DAILY_JOB_LIMIT = 100
ACCOUNT_STORAGE_TARGET_BYTES = 1_024_000_000
_workspace: ContextVar[str | None] = ContextVar("account_workspace", default=None)


class DailyJobLimitExceeded(Exception):
    pass


class AccountDataConflict(Exception):
    pass


class StorageLimitExceeded(Exception):
    pass


def _run_outcome(result: dict | None, error: str | None) -> RunOutcome:
    outcome = RunOutcome.failed(error, result=result) if error else RunOutcome.completed(result)
    return validate_run_outcome(outcome)


def account_data_dir() -> Path:
    path = Path(os.environ.get("MDK_ACCOUNT_DATA_DIR", str(ROOT / "var-account"))).resolve()
    legacy = Path(os.environ.get("MDK_DATA_DIR", str(ROOT / "var"))).resolve()
    if path == legacy or path in legacy.parents or legacy in path.parents:
        raise RuntimeError("Account data directory must be separate from the local workspace.")
    return path


def account_workspace_dir(workspace: str) -> Path:
    root = account_data_dir()
    if workspace == "owner":
        return root
    if not re.fullmatch(r"[0-9a-f]{64}", workspace):
        raise ValueError("Invalid account workspace identifier.")
    users = root / "users"
    if users.is_symlink() or (users / workspace).is_symlink():
        raise RuntimeError("Account workspace cannot be a symbolic link.")
    return users / workspace


@contextmanager
def account_workspace(workspace: str) -> Generator[None, None, None]:
    if os.environ.get("MDK_LOCAL_ACCOUNT") == "1":
        account_workspace_dir(workspace)
    token = _workspace.set(workspace)
    try:
        yield
    finally:
        _workspace.reset(token)


def account_workspaces() -> list[str]:
    root = account_data_dir()
    owner_path = root / "account.sqlite3"
    if not owner_path.exists():
        return []
    with closing(sqlite3.connect(f"{owner_path.as_uri()}?mode=ro", uri=True, timeout=30)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'owner'").fetchone():
            return []
        if not db.execute("SELECT 1 FROM owner WHERE singleton = 1").fetchone():
            return []
    users = root / "users"
    if users.is_symlink():
        raise RuntimeError("Account workspace directory cannot be a symbolic link.")
    if not users.exists():
        return ["owner"]
    workspaces = []
    for path in users.iterdir():
        if re.fullmatch(r"[0-9a-f]{64}", path.name):
            if path.is_symlink() or not path.is_dir():
                raise RuntimeError("Account workspace must be a directory, not a symbolic link.")
            workspaces.append(path.name)
    return ["owner", *sorted(workspaces)]


def data_dir() -> Path:
    if os.environ.get("MDK_LOCAL_ACCOUNT") == "1":
        workspace = _workspace.get()
        if workspace is None:
            raise RuntimeError("An authenticated account workspace is required.")
        return account_workspace_dir(workspace)
    return Path(os.environ.get("MDK_DATA_DIR", str(ROOT / "var"))).resolve()


def connect() -> sqlite3.Connection:
    data_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(data_dir() / "jobs.sqlite3", timeout=30)
    db.row_factory = sqlite3.Row
    if os.environ.get("MDK_LOCAL_ACCOUNT") == "1" and db.execute("PRAGMA auto_vacuum").fetchone()[0] != 1:
        pages = db.execute("PRAGMA page_count").fetchone()[0]
        db.execute("PRAGMA auto_vacuum = FULL")
        if pages:
            db.execute("VACUUM")
    db.execute("BEGIN IMMEDIATE")
    db.execute(
        """CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, smiles TEXT NOT NULL,
            status TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            result TEXT, error TEXT
        )"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, compounds TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS custom_targets (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, receptor TEXT NOT NULL,
            receptor_format TEXT NOT NULL, ligand TEXT NOT NULL,
            ligand_format TEXT NOT NULL, preparation TEXT NOT NULL, chain TEXT
        )"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS comparisons (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, target TEXT NOT NULL,
            compound_count INTEGER NOT NULL, result TEXT NOT NULL
        )"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS md_runs (
            id TEXT PRIMARY KEY, project_id TEXT, name TEXT NOT NULL, smiles TEXT NOT NULL,
            config TEXT NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            result TEXT, error TEXT
        )"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS mep_runs (
            id TEXT PRIMARY KEY, project_id TEXT, name TEXT NOT NULL,
            reactant_xyz TEXT NOT NULL, product_xyz TEXT NOT NULL,
            config TEXT NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            result TEXT, error TEXT
        )"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS fep_tasks (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL, name TEXT NOT NULL,
            kind TEXT NOT NULL, plan_id TEXT, leg_index INTEGER,
            payload TEXT NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            result TEXT, error TEXT
        )"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS calculator_runs (
            id TEXT PRIMARY KEY, project_id TEXT, name TEXT NOT NULL,
            geometry_xyz TEXT NOT NULL, config TEXT NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            result TEXT, error TEXT
        )"""
    )
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'job_submissions'").fetchone():
        db.execute("CREATE TABLE job_submissions (day TEXT PRIMARY KEY, count INTEGER NOT NULL)")
        db.execute(
            "INSERT INTO job_submissions SELECT date(created_at), COUNT(*) FROM jobs GROUP BY date(created_at)"
        )
    columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}
    if "project_id" not in columns:
        db.execute("ALTER TABLE jobs ADD COLUMN project_id TEXT")
    if "batch_id" not in columns:
        db.execute("ALTER TABLE jobs ADD COLUMN batch_id TEXT")
    if "target_id" not in columns:
        db.execute("ALTER TABLE jobs ADD COLUMN target_id TEXT NOT NULL DEFAULT '3sxr'")
    project_columns = {row["name"] for row in db.execute("PRAGMA table_info(projects)")}
    if "target_id" not in project_columns:
        db.execute("ALTER TABLE projects ADD COLUMN target_id TEXT NOT NULL DEFAULT '3sxr'")
    db.execute(
        "INSERT OR IGNORE INTO projects (id, name) VALUES (?, ?)",
        (DEFAULT_PROJECT_ID, "Example investigation"),
    )
    db.execute(
        "UPDATE jobs SET project_id = ? WHERE project_id IS NULL",
        (DEFAULT_PROJECT_ID,),
    )
    db.executemany(
        "INSERT OR IGNORE INTO projects (id, name, compounds, target_id) VALUES (?, ?, ?, ?)",
        [(f"benchmark-{case['id']}", f"Benchmark: {case['name']}", "[]", case["id"])
         for case in benchmark_cases.CASES],
    )
    db.commit()
    return db


def create_custom_target(
    name: str, receptor: str, receptor_format: str, ligand: str,
    ligand_format: str, preparation: str, chain: str | None,
) -> str:
    target_id = f"custom-{uuid.uuid4().hex}"
    with closing(connect()) as db, db:
        db.execute(
            """INSERT INTO custom_targets
               (id, name, receptor, receptor_format, ligand, ligand_format, preparation, chain)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (target_id, name, receptor, receptor_format, ligand, ligand_format, preparation, chain),
        )
    return target_id


def get_custom_target(target_id: str) -> dict | None:
    with closing(connect()) as db, db:
        row = db.execute("SELECT * FROM custom_targets WHERE id = ?", (target_id,)).fetchone()
    return dict(row) if row is not None else None


def list_custom_targets() -> list[dict]:
    with closing(connect()) as db, db:
        return [dict(row) for row in db.execute(
            "SELECT id, name, receptor_format, ligand_format, chain FROM custom_targets ORDER BY rowid"
        )]


def create_project(name: str, target_id: str = "3sxr") -> dict:
    project_id = uuid.uuid4().hex
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if target_id.startswith("custom-") and not db.execute(
            "SELECT 1 FROM custom_targets WHERE id = ?", (target_id,)
        ).fetchone():
            raise LookupError("Target not found.")
        db.execute(
            "INSERT INTO projects (id, name, compounds, target_id) VALUES (?, ?, ?, ?)",
            (project_id, name, "[]", target_id),
        )
    project = get_project(project_id)
    if project is None:
        raise RuntimeError("The newly created project could not be read.")
    return project


def get_project(project_id: str) -> dict | None:
    with closing(connect()) as db, db:
        row = db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        return None
    project = dict(row)
    project["compounds"] = json.loads(project["compounds"]) if project["compounds"] is not None else None
    return project


def list_projects() -> list[dict]:
    with closing(connect()) as db, db:
        return [dict(row) for row in db.execute(
            "SELECT id, name, created_at, target_id FROM projects ORDER BY rowid"
        )]


def save_compounds(project_id: str, compounds: list[dict]) -> bool:
    with closing(connect()) as db, db:
        result = db.execute(
            "UPDATE projects SET compounds = ? WHERE id = ?",
            (json.dumps(compounds), project_id),
        )
        return result.rowcount == 1


def _daily_job_usage(db: sqlite3.Connection) -> tuple[int, str]:
    row = db.execute(
        """SELECT COALESCE((SELECT count FROM job_submissions WHERE day = date('now')), 0),
                  strftime('%Y-%m-%dT00:00:00Z', 'now', '+1 day')"""
    ).fetchone()
    return row[0], row[1]


def account_daily_job_quota() -> dict[str, int | str]:
    with closing(connect()) as db:
        used, resets_at = _daily_job_usage(db)
    return {"used": used, "limit": ACCOUNT_DAILY_JOB_LIMIT, "resets_at": resets_at}


def save_comparison(result: dict) -> str:
    comparison_id = uuid.uuid4().hex
    with closing(connect()) as db, db:
        db.execute(
            "INSERT INTO comparisons VALUES (?, ?, ?, ?, ?)",
            (comparison_id, result["created_at"], result["target"], len(result["results"]), json.dumps(result)),
        )
    return comparison_id


def _job_directory_for_deletion(parent: str, identifier: str) -> Path | None:
    if not re.fullmatch(r"[0-9a-f]{32}", identifier):
        raise RuntimeError("Invalid job or batch directory identifier.")
    root = data_dir()
    directory = root / parent
    if directory.is_symlink():
        raise RuntimeError("Account job directory cannot be a symbolic link.")
    if directory.exists() and not directory.is_dir():
        raise RuntimeError("Account job directory is not a directory.")
    path = directory / identifier
    if path.is_symlink():
        raise RuntimeError("Account job files cannot be symbolic links.")
    if not path.exists():
        return None
    if not path.is_dir():
        raise RuntimeError("Account job files must be a directory.")
    for current, directories, files in os.walk(path, followlinks=False):
        for name in [*directories, *files]:
            entry = Path(current) / name
            info = entry.lstat()
            if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                raise RuntimeError("Account job files contain a symbolic link or unsupported file type.")
    if not shutil.rmtree.avoids_symlink_attacks:
        raise RuntimeError("Safe job file deletion is unavailable on this platform.")
    return path


def delete_account_record(kind: str, identifier: str) -> bool:
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if kind == "comparisons":
            return db.execute("DELETE FROM comparisons WHERE id = ?", (identifier,)).rowcount == 1
        if kind == "docking-jobs":
            job = db.execute("SELECT status, batch_id FROM jobs WHERE id = ?", (identifier,)).fetchone()
            if job is None:
                return False
            if job["status"] not in {"completed", "failed"}:
                raise AccountDataConflict("Queued or running jobs cannot be deleted.")
            batch_id = job["batch_id"]
            last_in_batch = batch_id and not db.execute(
                "SELECT 1 FROM jobs WHERE batch_id = ? AND id != ?", (batch_id, identifier)
            ).fetchone()
            paths = [_job_directory_for_deletion("jobs", identifier)]
            if last_in_batch:
                paths.append(_job_directory_for_deletion("batches", batch_id))
            for path in paths:
                if path is not None:
                    shutil.rmtree(path)
            db.execute("DELETE FROM jobs WHERE id = ?", (identifier,))
            return True
        if kind == "md-runs":
            run = db.execute(
                "SELECT status FROM md_runs WHERE id = ?", (identifier,)
            ).fetchone()
            if run is None:
                return False
            if run["status"] not in {"completed", "failed"}:
                raise AccountDataConflict("Queued or running MD runs cannot be deleted.")
            path = _job_directory_for_deletion("md-runs", identifier)
            if path is not None:
                shutil.rmtree(path)
            db.execute("DELETE FROM md_runs WHERE id = ?", (identifier,))
            return True
        if kind == "mep-runs":
            run = db.execute(
                "SELECT status FROM mep_runs WHERE id = ?", (identifier,)
            ).fetchone()
            if run is None:
                return False
            if run["status"] not in {"completed", "failed"}:
                raise AccountDataConflict("Queued or running MEP runs cannot be deleted.")
            path = _job_directory_for_deletion("mep-runs", identifier)
            if path is not None:
                shutil.rmtree(path)
            db.execute("DELETE FROM mep_runs WHERE id = ?", (identifier,))
            return True
        if kind == "fep-tasks":
            task = db.execute("SELECT status FROM fep_tasks WHERE id = ?", (identifier,)).fetchone()
            if task is None:
                return False
            if task["status"] not in {"completed", "failed"}:
                raise AccountDataConflict("Queued or running FEP tasks cannot be deleted.")
            if db.execute("SELECT 1 FROM fep_tasks WHERE plan_id = ?", (identifier,)).fetchone():
                raise AccountDataConflict("Delete this plan's FEP legs and reports first.")
            if db.execute(
                "SELECT 1 FROM fep_tasks WHERE kind = 'gather' AND status IN ('queued', 'running') "
                "AND EXISTS (SELECT 1 FROM json_each(fep_tasks.payload, '$.run_ids') WHERE value = ?)",
                (identifier,),
            ).fetchone():
                raise AccountDataConflict("A queued or running FEP report uses this leg.")
            path = _job_directory_for_deletion("fep-runs", identifier)
            if path is not None:
                shutil.rmtree(path)
            db.execute("DELETE FROM fep_tasks WHERE id = ?", (identifier,))
            return True
        if kind == "targets":
            if not db.execute("SELECT 1 FROM custom_targets WHERE id = ?", (identifier,)).fetchone():
                return False
            if db.execute("SELECT 1 FROM projects WHERE target_id = ?", (identifier,)).fetchone() or db.execute(
                "SELECT 1 FROM jobs WHERE target_id = ?", (identifier,)
            ).fetchone():
                raise AccountDataConflict("Delete projects and jobs using this target first.")
            db.execute("DELETE FROM custom_targets WHERE id = ?", (identifier,))
            return True
        if kind == "projects":
            if not db.execute("SELECT 1 FROM projects WHERE id = ?", (identifier,)).fetchone():
                return False
            builtins = {DEFAULT_PROJECT_ID, *(f"benchmark-{case['id']}" for case in benchmark_cases.CASES)}
            if identifier in builtins:
                raise AccountDataConflict("Built-in projects cannot be deleted; clear their saved compounds instead.")
            if db.execute("SELECT 1 FROM jobs WHERE project_id = ?", (identifier,)).fetchone():
                raise AccountDataConflict("Delete the project's jobs first.")
            if db.execute("SELECT 1 FROM fep_tasks WHERE project_id = ?", (identifier,)).fetchone():
                raise AccountDataConflict("Delete the project's FEP tasks first.")
            db.execute("DELETE FROM projects WHERE id = ?", (identifier,))
            return True
        if kind == "project-compounds":
            return db.execute("UPDATE projects SET compounds = '[]' WHERE id = ?", (identifier,)).rowcount == 1
    raise ValueError("Invalid account data type.")


def get_comparison(comparison_id: str) -> dict | None:
    with closing(connect()) as db:
        row = db.execute("SELECT result FROM comparisons WHERE id = ?", (comparison_id,)).fetchone()
    return json.loads(row["result"]) if row is not None else None


def account_storage_bytes() -> int:
    root = data_dir()
    paths = [root / name for name in (
        "jobs.sqlite3", "jobs.sqlite3-wal", "jobs.sqlite3-shm", "jobs.sqlite3-journal",
        "jobs", "batches", "target-inputs", "md-runs", "mep-runs", "fep-runs",
    )]
    total = 0
    while paths:
        path = paths.pop()
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise RuntimeError("Account storage cannot contain symbolic links.")
        if stat.S_ISDIR(info.st_mode):
            with os.scandir(path) as entries:
                paths.extend(Path(entry.path) for entry in entries)
        elif stat.S_ISREG(info.st_mode):
            total += info.st_size
        else:
            raise RuntimeError("Account storage contains an unsupported file type.")
    return total


def account_storage_limit_bytes() -> int:
    configured = os.environ.get("MDK_ACCOUNT_STORAGE_LIMIT_BYTES")
    if configured is None:
        return ACCOUNT_STORAGE_TARGET_BYTES
    if not configured.isascii() or not configured.isdecimal() or int(configured) < 1:
        raise RuntimeError("MDK_ACCOUNT_STORAGE_LIMIT_BYTES must be a positive integer.")
    return int(configured)


def enforce_account_storage_limit(additional_bytes: int = 0) -> None:
    if os.environ.get("MDK_LOCAL_ACCOUNT") != "1":
        return
    used = account_storage_bytes()
    limit = account_storage_limit_bytes()
    if used + additional_bytes >= limit:
        raise StorageLimitExceeded(
            f"Account storage limit of {limit} bytes would be exceeded."
        )


def account_dashboard() -> dict:
    with closing(connect()) as db:
        comparisons = [dict(row) for row in db.execute(
            "SELECT id, created_at, target, compound_count FROM comparisons ORDER BY rowid DESC"
        )]
        projects = [dict(row) for row in db.execute(
            """SELECT id, name, compounds IS NOT NULL AND compounds != '[]' AS has_compounds
               FROM projects ORDER BY rowid DESC"""
        )]
        targets = [dict(row) for row in db.execute(
            "SELECT id, name, receptor_format, ligand_format FROM custom_targets ORDER BY rowid DESC"
        )]
        rows = db.execute(
            """SELECT jobs.id, jobs.name, jobs.status, jobs.created_at, jobs.result, jobs.error,
                      jobs.project_id, projects.name AS project_name
               FROM jobs LEFT JOIN projects ON jobs.project_id = projects.id ORDER BY jobs.rowid DESC"""
        ).fetchall()
        md_rows = db.execute(
            """SELECT md_runs.id, md_runs.name, md_runs.status, md_runs.created_at,
                      md_runs.result, md_runs.error, md_runs.project_id,
                      projects.name AS project_name
               FROM md_runs LEFT JOIN projects ON md_runs.project_id = projects.id
               ORDER BY md_runs.rowid DESC"""
        ).fetchall()
        fep_tasks = [dict(row) for row in db.execute(
            "SELECT id, name, kind, status, created_at FROM fep_tasks ORDER BY rowid DESC"
        )]
    docking_jobs = []
    for row in rows:
        job = dict(row)
        raw_result = job.pop("result")
        result = json.loads(raw_result) if raw_result else None
        job["score"] = result.get("score") if result is not None else None
        job["has_pose"] = bool(result and result.get("pose_sdf"))
        docking_jobs.append(job)
    md_runs = []
    for row in md_rows:
        run = dict(row)
        raw_result = run.pop("result")
        result = json.loads(raw_result) if raw_result else None
        run["has_trajectory"] = bool(result and result.get("trajectory_sdf"))
        md_runs.append(run)
    storage_bytes = account_storage_bytes()
    return {
        "storage_bytes": storage_bytes,
        "storage_target_bytes": ACCOUNT_STORAGE_TARGET_BYTES,
        "storage_target_remaining_bytes": max(0, ACCOUNT_STORAGE_TARGET_BYTES - storage_bytes),
        "docking_enabled": os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1",
        "projects": projects,
        "targets": targets,
        "comparisons": comparisons,
        "docking_jobs": docking_jobs,
        "md_runs": md_runs,
        "fep_tasks": fep_tasks,
    }


def create_jobs(
    project_id: str, compounds: list[dict], *, save_input: bool = True
) -> tuple[str, list[str]]:
    batch_id = uuid.uuid4().hex
    job_ids = [uuid.uuid4().hex for _ in compounds]
    enforce_account_storage_limit()
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        project = db.execute("SELECT target_id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if project is None:
            raise LookupError("Project not found.")
        if os.environ.get("MDK_LOCAL_ACCOUNT") == "1":
            submitted, _ = _daily_job_usage(db)
            if submitted + len(compounds) > ACCOUNT_DAILY_JOB_LIMIT:
                raise DailyJobLimitExceeded(
                    f"Daily limit of {ACCOUNT_DAILY_JOB_LIMIT} docking jobs would be exceeded; it resets at midnight UTC."
                )
        if save_input:
            db.execute(
                "UPDATE projects SET compounds = ? WHERE id = ?",
                (json.dumps(compounds), project_id),
            )
        db.executemany(
            "INSERT INTO jobs (id, name, smiles, status, project_id, batch_id, target_id) VALUES (?, ?, ?, 'queued', ?, ?, ?)",
            [(job_id, compound["name"], compound["smiles"], project_id, batch_id, project["target_id"])
             for job_id, compound in zip(job_ids, compounds)],
        )
        db.execute(
            """INSERT INTO job_submissions (day, count) VALUES (date('now'), ?)
               ON CONFLICT(day) DO UPDATE SET count = count + excluded.count""",
            (len(compounds),),
        )
    return batch_id, job_ids


def create_job(name: str, smiles: str) -> str:
    _, job_ids = create_jobs(
        DEFAULT_PROJECT_ID, [{"name": name, "smiles": smiles}], save_input=False
    )
    return job_ids[0]


def create_md_run(
    project_id: str,
    name: str,
    smiles: str,
    config: dict,
) -> str:
    run_id = uuid.uuid4().hex
    with closing(connect()) as db, db:
        project = db.execute(
            "SELECT id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if project is None:
            raise LookupError("Project not found.")
        if os.environ.get("MDK_LOCAL_ACCOUNT") == "1":
            submitted, _ = _daily_job_usage(db)
            if submitted + 1 > ACCOUNT_DAILY_JOB_LIMIT:
                raise DailyJobLimitExceeded(
                    f"Daily limit of {ACCOUNT_DAILY_JOB_LIMIT} docking and MD jobs would be exceeded; it resets at midnight UTC."
                )
        db.execute(
            """INSERT INTO md_runs
               (id, project_id, name, smiles, config, status)
               VALUES (?, ?, ?, ?, ?, 'queued')""",
            (run_id, project_id, name, smiles, json.dumps(config)),
        )
        db.execute(
            """INSERT INTO job_submissions (day, count) VALUES (date('now'), 1)
               ON CONFLICT(day) DO UPDATE SET count = count + 1"""
        )
    return run_id


def create_calculator_run(project_id: str, name: str, geometry_xyz: str, config: dict) -> str:
    run_id = uuid.uuid4().hex
    with closing(connect()) as db, db:
        if db.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone() is None:
            raise LookupError("Project not found.")
        if os.environ.get("MDK_LOCAL_ACCOUNT") == "1":
            submitted, _ = _daily_job_usage(db)
            if submitted + 1 > ACCOUNT_DAILY_JOB_LIMIT:
                raise DailyJobLimitExceeded(
                    f"Daily limit of {ACCOUNT_DAILY_JOB_LIMIT} docking and workflow jobs would be exceeded; it resets at midnight UTC."
                )
        db.execute(
            """INSERT INTO calculator_runs
               (id, project_id, name, geometry_xyz, config, status)
               VALUES (?, ?, ?, ?, ?, 'queued')""",
            (run_id, project_id, name, geometry_xyz, json.dumps(config)),
        )
        db.execute(
            """INSERT INTO job_submissions (day, count) VALUES (date('now'), 1)
               ON CONFLICT(day) DO UPDATE SET count = count + 1"""
        )
    return run_id


def list_calculator_runs(project_id: str) -> list[dict]:
    with closing(connect()) as db:
        rows = db.execute(
            """SELECT id, project_id, name, config, status, created_at, result, error
               FROM calculator_runs WHERE project_id = ? ORDER BY rowid DESC""",
            (project_id,),
        ).fetchall()
    runs = []
    for row in rows:
        run = dict(row)
        run["config"] = json.loads(run["config"])
        run["result"] = json.loads(run["result"]) if run["result"] else None
        runs.append(run)
    return runs


def get_calculator_run(run_id: str) -> dict | None:
    with closing(connect()) as db:
        row = db.execute("SELECT * FROM calculator_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    run = dict(row)
    run["config"] = json.loads(run["config"])
    run["result"] = json.loads(run["result"]) if run["result"] else None
    return run


def get_calculator_run_full(run_id: str) -> dict | None:
    with closing(connect()) as db:
        row = db.execute("SELECT * FROM calculator_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    run = dict(row)
    run["config"] = json.loads(run["config"])
    run["result"] = json.loads(run["result"]) if run["result"] else None
    return run


def claim_calculator_run() -> dict | None:
    with closing(connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM calculator_runs WHERE status = 'queued' ORDER BY rowid LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        db.execute("UPDATE calculator_runs SET status = 'running' WHERE id = ?", (row["id"],))
        return dict(row)


def finish_calculator_run(run_id: str, *, result: dict | None = None, error: str | None = None) -> None:
    outcome = _run_outcome(result, error)
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE calculator_runs SET status = ?, result = ?, error = ? WHERE id = ?",
            (
                outcome.status.value,
                json.dumps(outcome.result) if outcome.result is not None else None,
                outcome.error,
                run_id,
            ),
        )


def fail_interrupted_calculator_runs() -> None:
    with closing(connect()) as db:
        db.execute(
            "UPDATE calculator_runs SET status = 'failed', error = 'Worker stopped before this calculator run completed.' "
            "WHERE status = 'running'"
        )


def create_mep_run(
    project_id: str,
    name: str,
    reactant_xyz: str,
    product_xyz: str,
    config: dict,
) -> str:
    run_id = uuid.uuid4().hex
    with closing(connect()) as db, db:
        project = db.execute(
            "SELECT id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if project is None:
            raise LookupError("Project not found.")
        if os.environ.get("MDK_LOCAL_ACCOUNT") == "1":
            submitted, _ = _daily_job_usage(db)
            if submitted + 1 > ACCOUNT_DAILY_JOB_LIMIT:
                raise DailyJobLimitExceeded(
                    f"Daily limit of {ACCOUNT_DAILY_JOB_LIMIT} docking and workflow jobs would be exceeded; it resets at midnight UTC."
                )
        db.execute(
            """INSERT INTO mep_runs
               (id, project_id, name, reactant_xyz, product_xyz, config, status)
               VALUES (?, ?, ?, ?, ?, ?, 'queued')""",
            (
                run_id,
                project_id,
                name,
                reactant_xyz,
                product_xyz,
                json.dumps(config),
            ),
        )
        db.execute(
            """INSERT INTO job_submissions (day, count) VALUES (date('now'), 1)
               ON CONFLICT(day) DO UPDATE SET count = count + 1"""
        )
    return run_id


def create_fep_task(
    project_id: str, name: str, kind: str, payload: dict, *,
    plan_id: str | None = None, leg_index: int | None = None,
) -> str:
    """Queue one FEP stage, checking dependencies within the same transaction."""
    task_id = uuid.uuid4().hex
    enforce_account_storage_limit(len(json.dumps(payload).encode("utf-8")))
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
            raise LookupError("Project not found.")
        if kind in {"leg", "gather"}:
            plan = db.execute(
                "SELECT * FROM fep_tasks WHERE id = ? AND project_id = ? AND kind = 'plan'",
                (plan_id, project_id),
            ).fetchone()
            if plan is None:
                raise LookupError("FEP plan not found.")
            if plan["status"] != "completed" or not plan["result"]:
                raise ValueError("The FEP plan must complete before queuing this stage.")
            transformations = json.loads(plan["result"])["transformations"]
            if kind == "leg":
                if leg_index is None or leg_index < 0 or leg_index >= len(transformations):
                    raise ValueError("Invalid transformation index.")
                if db.execute(
                    "SELECT 1 FROM fep_tasks WHERE plan_id = ? AND kind = 'leg' AND leg_index = ? "
                    "AND status IN ('queued', 'running', 'completed')",
                    (plan_id, leg_index),
                ).fetchone():
                    raise ValueError("This leg is already queued, running, or completed.")
            else:
                if db.execute(
                    "SELECT 1 FROM fep_tasks WHERE plan_id = ? AND kind = 'gather' "
                    "AND status IN ('queued', 'running')", (plan_id,),
                ).fetchone():
                    raise ValueError("A report for this plan is already queued or running.")
                completed = db.execute(
                    "SELECT id, leg_index FROM fep_tasks WHERE plan_id = ? AND kind = 'leg' "
                    "AND status = 'completed' ORDER BY leg_index",
                    (plan_id,),
                ).fetchall()
                if [row["leg_index"] for row in completed] != list(range(len(transformations))):
                    raise ValueError("Every planned complex and solvent leg must complete before gathering.")
                payload = {"run_ids": [row["id"] for row in completed]}
        elif kind != "plan":
            raise ValueError("Invalid FEP task kind.")
        if os.environ.get("MDK_LOCAL_ACCOUNT") == "1":
            submitted, _ = _daily_job_usage(db)
            if submitted + 1 > ACCOUNT_DAILY_JOB_LIMIT:
                raise DailyJobLimitExceeded(
                    f"Daily limit of {ACCOUNT_DAILY_JOB_LIMIT} jobs would be exceeded; it resets at midnight UTC."
                )
        db.execute(
            """INSERT INTO fep_tasks
               (id, project_id, name, kind, plan_id, leg_index, payload, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'queued')""",
            (task_id, project_id, name, kind, plan_id, leg_index, json.dumps(payload)),
        )
        db.execute(
            """INSERT INTO job_submissions (day, count) VALUES (date('now'), 1)
               ON CONFLICT(day) DO UPDATE SET count = count + 1"""
        )
    return task_id


def _fep_task(row: sqlite3.Row, *, include_payload: bool = False) -> dict:
    task = dict(row)
    if include_payload:
        task["payload"] = json.loads(task["payload"])
    task["result"] = json.loads(task["result"]) if task["result"] else None
    return task


def get_fep_task(task_id: str, *, include_payload: bool = False) -> dict | None:
    columns = "*" if include_payload else (
        "id, project_id, name, kind, plan_id, leg_index, status, created_at, result, error"
    )
    with closing(connect()) as db:
        row = db.execute(f"SELECT {columns} FROM fep_tasks WHERE id = ?", (task_id,)).fetchone()
    return _fep_task(row, include_payload=include_payload) if row is not None else None


def list_fep_tasks(project_id: str) -> list[dict]:
    with closing(connect()) as db:
        rows = db.execute(
            "SELECT id, project_id, name, kind, plan_id, leg_index, status, created_at, result, error "
            "FROM fep_tasks WHERE project_id = ? ORDER BY rowid DESC", (project_id,)
        ).fetchall()
    return [_fep_task(row) for row in rows]


def claim_fep_task() -> dict | None:
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM fep_tasks WHERE status = 'queued' ORDER BY rowid LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        db.execute("UPDATE fep_tasks SET status = 'running' WHERE id = ?", (row["id"],))
        return _fep_task(row, include_payload=True)


def finish_fep_task(task_id: str, *, result: dict | None = None, error: str | None = None) -> None:
    outcome = _run_outcome(result, error)
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE fep_tasks SET status = ?, result = ?, error = ? WHERE id = ?",
            (outcome.status.value, json.dumps(outcome.result) if outcome.result is not None else None,
             outcome.error, task_id),
        )


def fail_interrupted_fep_tasks() -> None:
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE fep_tasks SET status = 'failed', error = 'Worker stopped before this FEP task completed.' "
            "WHERE status = 'running'"
        )


def list_md_runs(project_id: str) -> list[dict]:
    with closing(connect()) as db:
        rows = db.execute(
            """SELECT id, project_id, name, smiles, config, status,
                      created_at, result, error
               FROM md_runs WHERE project_id = ? ORDER BY rowid DESC""",
            (project_id,),
        ).fetchall()
    runs = []
    for row in rows:
        run = dict(row)
        run["config"] = json.loads(run["config"])
        result = json.loads(run["result"]) if run["result"] else None
        if result is not None:
            result = {
                key: value
                for key, value in result.items()
                if key not in {"trajectory_sdf", "final_sdf", "energies_csv"}
            }
        run["result"] = result
        runs.append(run)
    return runs


def list_mep_runs(project_id: str) -> list[dict]:
    with closing(connect()) as db:
        rows = db.execute(
            """SELECT id, project_id, name, config, status, created_at, result, error
               FROM mep_runs WHERE project_id = ? ORDER BY rowid DESC""",
            (project_id,),
        ).fetchall()
    runs = []
    for row in rows:
        run = dict(row)
        run["config"] = json.loads(run["config"])
        result = json.loads(run["result"]) if run["result"] else None
        if result is not None:
            result = {
                key: value
                for key, value in result.items()
                if key not in {"path_xyz", "path_sdf", "energies_csv", "neb_log", "climb_log"}
            }
        run["result"] = result
        runs.append(run)
    return runs


def get_md_run(run_id: str) -> dict | None:
    with closing(connect()) as db:
        row = db.execute("SELECT * FROM md_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    run = dict(row)
    run["config"] = json.loads(run["config"])
    result = json.loads(run["result"]) if run["result"] else None
    if result is not None:
        result = {
            key: value
            for key, value in result.items()
            if key not in {
                "trajectory_sdf",
                "final_sdf",
                "energies_csv",
            }
        }
    run["result"] = result
    return run


def get_md_run_full(run_id: str) -> dict | None:
    with closing(connect()) as db:
        row = db.execute("SELECT * FROM md_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    run = dict(row)
    run["config"] = json.loads(run["config"])
    run["result"] = json.loads(run["result"]) if run["result"] else None
    return run


def get_mep_run(run_id: str) -> dict | None:
    with closing(connect()) as db:
        row = db.execute("SELECT * FROM mep_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    run = dict(row)
    run["config"] = json.loads(run["config"])
    result = json.loads(run["result"]) if run["result"] else None
    if result is not None:
        result = {
            key: value
            for key, value in result.items()
            if key not in {"path_xyz", "energies_csv", "neb_log", "climb_log"}
        }
    run["result"] = result
    return run


def get_mep_run_full(run_id: str) -> dict | None:
    with closing(connect()) as db:
        row = db.execute("SELECT * FROM mep_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    run = dict(row)
    run["config"] = json.loads(run["config"])
    run["result"] = json.loads(run["result"]) if run["result"] else None
    return run


def claim_mep_run() -> dict | None:
    with closing(connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM mep_runs WHERE status = 'queued' ORDER BY rowid LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        db.execute("UPDATE mep_runs SET status = 'running' WHERE id = ?", (row["id"],))
        return dict(row)


def finish_mep_run(run_id: str, *, result: dict | None = None, error: str | None = None) -> None:
    outcome = _run_outcome(result, error)
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE mep_runs SET status = ?, result = ?, error = ? WHERE id = ?",
            (
                outcome.status.value,
                json.dumps(outcome.result) if outcome.result is not None else None,
                outcome.error,
                run_id,
            ),
        )


def fail_interrupted_mep_runs() -> None:
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE mep_runs SET status = 'failed', error = 'Worker stopped before this MEP run completed.' "
            "WHERE status = 'running'"
        )


def claim_md_run() -> dict | None:
    with closing(connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM md_runs WHERE status = 'queued' ORDER BY rowid LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        db.execute("UPDATE md_runs SET status = 'running' WHERE id = ?", (row["id"],))
        return dict(row)


def finish_md_run(run_id: str, *, result: dict | None = None, error: str | None = None) -> None:
    outcome = _run_outcome(result, error)
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE md_runs SET status = ?, result = ?, error = ? WHERE id = ?",
            (
                outcome.status.value,
                json.dumps(outcome.result) if outcome.result is not None else None,
                outcome.error,
                run_id,
            ),
        )


def fail_interrupted_md_runs() -> None:
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE md_runs SET status = 'failed', error = 'Worker stopped before this MD run completed.' "
            "WHERE status = 'running'"
        )


def list_jobs(project_id: str) -> list[dict]:
    with closing(connect()) as db, db:
        rows = db.execute(
            """SELECT id, name, smiles, status, created_at, result, error, batch_id, target_id
               FROM jobs WHERE project_id = ? ORDER BY rowid DESC""",
            (project_id,),
        ).fetchall()
    result = []
    for row in rows:
        job = dict(row)
        raw_result = job.pop("result")
        details = json.loads(raw_result) if raw_result else None
        job["score"] = details["score"] if details is not None else None
        job["has_pose"] = bool(details is not None and details.get("pose_sdf"))
        job["target_id"] = row["target_id"] if "target_id" in row.keys() else None
        result.append(job)
    return result


def get_job(job_id: str) -> dict | None:
    with closing(connect()) as db, db:
        row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        return None
    job = dict(row)
    job["result"] = json.loads(job["result"]) if job["result"] else None
    return job


def claim_job() -> dict | None:
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM jobs WHERE status = 'queued' ORDER BY rowid LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        db.execute("UPDATE jobs SET status = 'running' WHERE id = ?", (row["id"],))
        return dict(row)


def finish_job(job_id: str, *, result: dict | None = None, error: str | None = None) -> None:
    outcome = _run_outcome(result, error)
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE jobs SET status = ?, result = ?, error = ? WHERE id = ?",
            (outcome.status.value, json.dumps(outcome.result) if outcome.result else None, outcome.error, job_id),
        )


def fail_interrupted_jobs() -> None:
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE jobs SET status = 'failed', error = ? WHERE status = 'running'",
            ("Worker stopped during this job. Submit it again.",),
        )
