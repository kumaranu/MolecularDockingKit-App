"""Streaming export of the saved records in one account workspace."""

from __future__ import annotations

import fcntl
import json
import re
import sqlite3
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

from app import jobs


class ExportInProgress(Exception):
    pass


class AccountExport:
    def __init__(self) -> None:
        self.lock = (jobs.data_dir() / ".export.lock").open("a+b")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            self.lock.close()
            raise ExportInProgress("An account export is already in progress.") from exc
        try:
            self.temporary = tempfile.TemporaryDirectory(prefix="mdk-account-export-")
        except BaseException:
            self.lock.close()
            raise
        self.database = Path(self.temporary.name) / "snapshot.sqlite3"
        try:
            with closing(jobs.connect()) as source, closing(sqlite3.connect(self.database)) as destination:
                source.backup(destination)
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        try:
            self.temporary.cleanup()
        finally:
            self.lock.close()

    def stream(self) -> Iterator[bytes]:
        try:
            yield from export_records(self.database)
        finally:
            self.close()


class _ZipStream:
    def __init__(self) -> None:
        self.pending = bytearray()
        self.position = 0

    def write(self, data: bytes) -> int:
        self.pending.extend(data)
        self.position += len(data)
        return len(data)

    def tell(self) -> int:
        return self.position

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass

    def drain(self) -> bytes:
        data = bytes(self.pending)
        self.pending.clear()
        return data


def export_records(database: Path) -> Iterator[bytes]:
    """Export a consistent SQLite snapshot without temporary archive files."""
    stream = _ZipStream()
    with closing(sqlite3.connect(
        f"{database.as_uri()}?mode=ro", uri=True, timeout=30, check_same_thread=False
    )) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            for table, json_fields in (
                ("projects", ("compounds",)),
                ("custom_targets", ()),
                ("jobs", ("result",)),
                ("comparisons", ("result",)),
                ("md_runs", ("config", "result")),
                ("fep_tasks", ("payload", "result")),
            ):
                for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid"):
                    record = dict(row)
                    record_id = record["id"]
                    if not re.fullmatch(r"[a-zA-Z0-9_-]+", record_id):
                        raise ValueError(f"Invalid {table} identifier in account database.")
                    for field in json_fields:
                        if record[field] is not None:
                            record[field] = json.loads(record[field])
                    with archive.open(f"{table}/{record_id}.json", "w", force_zip64=True) as output:
                        for piece in json.JSONEncoder(ensure_ascii=False, indent=2).iterencode(record):
                            for offset in range(0, len(piece), 32768):
                                output.write(piece[offset:offset + 32768].encode("utf-8"))
                                if len(stream.pending) >= 65536:
                                    yield stream.drain()
                    if stream.pending:
                        yield stream.drain()
        if stream.pending:
            yield stream.drain()
