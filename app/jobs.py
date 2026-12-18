"""Local-only SQLite queue for the experimental docking demo."""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    return Path(os.environ.get("MDK_DATA_DIR", str(ROOT / "var"))).resolve()


def connect() -> sqlite3.Connection:
    data_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(data_dir() / "jobs.sqlite3", timeout=30)
    db.row_factory = sqlite3.Row
    db.execute(
        """CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, smiles TEXT NOT NULL,
            status TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            result TEXT, error TEXT
        )"""
    )
    db.commit()
    return db


def create_job(name: str, smiles: str) -> str:
    job_id = uuid.uuid4().hex
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        count = db.execute(
            "SELECT count(*) FROM jobs WHERE status IN ('queued', 'running')"
        ).fetchone()[0]
        if count >= 5:
            raise ValueError("The local queue is full. Wait for a job to finish.")
        db.execute(
            "INSERT INTO jobs (id, name, smiles, status) VALUES (?, ?, ?, 'queued')",
            (job_id, name, smiles),
        )
    return job_id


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
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE jobs SET status = ?, result = ?, error = ? WHERE id = ?",
            ("failed" if error else "completed", json.dumps(result) if result else None, error, job_id),
        )


def fail_interrupted_jobs() -> None:
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE jobs SET status = 'failed', error = ? WHERE status = 'running'",
            ("Worker stopped during this job. Submit it again.",),
        )
