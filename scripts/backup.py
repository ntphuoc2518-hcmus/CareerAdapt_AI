"""Back up the running system's data, check every copy, and keep a fixed number of days (5.87).

Usage (from the project folder):
    python scripts/backup.py                      # one backup now into ./backups
    python scripts/backup.py --dest /srv/backups --keep-days 14
    python scripts/backup.py --every-hours 24     # keep running: one backup a day (used by docker-compose)
    python scripts/backup.py --verify backups/20261128-020000
    python scripts/backup.py --restore backups/20261128-020000 --yes   # server stopped first

What is copied: the learning database, the accounts database (SQLite online backup, safe while the server runs) and
the question-bank overrides file. Each backup folder gets a manifest.json with row counts and a SHA-256 per file, and
is checked by opening the copies and running ``PRAGMA integrity_check``. A backup that fails the check is renamed
``*.FAILED`` and the command exits with code 1, so a scheduler or monitor can notice.

Paths come from the same environment variables the server uses (CAREERADAPT_DB, CAREERADAPT_ACCOUNTS_DB,
CAREERADAPT_QUESTION_BANK_OVERRIDES_PATH), so the backup always reads the files the server writes.
Restoring (``--restore``) is deliberate: it needs ``--yes``, runs only on a backup that passes ``--verify``, first saves
the current data as a new backup (so a restore can itself be undone) and writes each database back with SQLite's
backup API, which also settles the -wal/-shm files; nothing is deleted. Stop the server before restoring
(docs/TRIEN_KHAI.md). Apart from a restore, the live databases are only ever read here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
STAMP = "%Y%m%d-%H%M%S"
# Tables whose row counts are recorded, so a restore can be compared with what was backed up.
COUNTED = {"accounts.sqlite3": ("accounts", "sessions"), "careeradapt.sqlite3": ("career_runs", "final_assessments", "ai_conversations")}


def sources() -> dict[str, Path]:
    return {
        "careeradapt.sqlite3": Path(os.getenv("CAREERADAPT_DB", DATA / "careeradapt.sqlite3")),
        "accounts.sqlite3": Path(os.getenv("CAREERADAPT_ACCOUNTS_DB", DATA / "accounts.sqlite3")),
        "question_bank_overrides_v1.json": Path(os.getenv("CAREERADAPT_QUESTION_BANK_OVERRIDES_PATH", DATA / "question_bank_overrides_v1.json")),
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_sqlite(source: Path, target: Path) -> None:
    # Read-only on the live file; the online backup copies a consistent snapshot even while the server writes.
    live = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True, timeout=30)
    copy = sqlite3.connect(target)
    try:
        live.backup(copy)
    finally:
        copy.close()
        live.close()


def _check_sqlite(path: Path, tables: tuple[str, ...]) -> dict:
    # closing(): "with connect()" alone only ends the transaction; Windows keeps the file locked until it is closed.
    with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as conn:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        present = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        counts = {table: conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] for table in tables if table in present}
    return {"integrity": integrity, "rows": counts}


def backup(dest: Path, now: datetime | None = None) -> Path:
    """One backup folder. Raises RuntimeError (after renaming the folder *.FAILED) if a copy does not check out."""
    now = now or datetime.now()
    folder = dest / now.strftime(STAMP)
    folder.mkdir(parents=True, exist_ok=False)
    manifest = {"created_at": now.isoformat(timespec="seconds"), "files": {}}
    problems = []
    for name, source in sources().items():
        if not source.exists():
            manifest["files"][name] = {"skipped": "not found"}
            if name.endswith(".sqlite3"):
                problems.append(f"{name}: source not found at {source}")
            continue
        target = folder / name
        if name.endswith(".sqlite3"):
            _copy_sqlite(source, target)
            check = _check_sqlite(target, COUNTED.get(name, ()))
            if check["integrity"] != "ok":
                problems.append(f"{name}: integrity_check returned {check['integrity']}")
        else:
            shutil.copy2(source, target)
            check = {}
            try:
                json.loads(target.read_text(encoding="utf-8"))
            except ValueError as error:
                problems.append(f"{name}: not valid JSON ({error})")
        manifest["files"][name] = {"bytes": target.stat().st_size, "sha256": _sha256(target), **check}
    manifest["ok"] = not problems
    manifest["problems"] = problems
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if problems:
        failed = folder.with_name(folder.name + ".FAILED")
        folder.rename(failed)
        raise RuntimeError(f"Backup {failed} failed: " + "; ".join(problems))
    return folder


def verify(folder: Path) -> list[str]:
    """Re-check a backup folder against its manifest. Returns the problems found (empty = restorable)."""
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for name, info in manifest["files"].items():
        if "skipped" in info:
            continue
        path = folder / name
        if not path.exists():
            problems.append(f"{name}: missing")
            continue
        if _sha256(path) != info["sha256"]:
            problems.append(f"{name}: checksum differs from the manifest")
        if name.endswith(".sqlite3"):
            check = _check_sqlite(path, tuple(info.get("rows", {})))
            if check["integrity"] != "ok":
                problems.append(f"{name}: integrity_check returned {check['integrity']}")
            if check["rows"] != info.get("rows", {}):
                problems.append(f"{name}: row counts differ from the manifest")
    return problems


def restore(folder: Path, dest: Path) -> Path:
    """Write a verified backup back over the live data. Returns the safety backup taken of the data it replaced."""
    problems = verify(folder)
    if problems:
        raise RuntimeError("Backup did not pass verification: " + "; ".join(problems))
    safety = backup(dest)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for name, target in sources().items():
        info = manifest["files"].get(name, {})
        if "skipped" in info or not (folder / name).exists():
            continue
        if name.endswith(".sqlite3"):
            target.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(f"file:{(folder / name).as_posix()}?mode=ro", uri=True)) as saved,                     closing(sqlite3.connect(target, timeout=30)) as live:
                saved.backup(live)
            check = _check_sqlite(target, tuple(info.get("rows", {})))
            if check["integrity"] != "ok" or check["rows"] != info.get("rows", {}):
                raise RuntimeError(f"{name}: restored copy does not match the backup ({check})")
        else:
            shutil.copy2(folder / name, target)
    return safety


def prune(dest: Path, keep_days: int, now: datetime | None = None) -> list[Path]:
    """Delete good backups older than ``keep_days``; the newest good backup is always kept. Failed ones are left for a look."""
    now = now or datetime.now()
    good = []
    for folder in dest.iterdir() if dest.exists() else []:
        try:
            good.append((datetime.strptime(folder.name, STAMP), folder))
        except ValueError:
            continue
    good.sort()
    removed = []
    for created, folder in good[:-1]:
        if now - created > timedelta(days=keep_days):
            shutil.rmtree(folder)
            removed.append(folder)
    return removed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Back up CareerAdapt AI data and check the copies.")
    parser.add_argument("--dest", type=Path, default=Path(os.getenv("CAREERADAPT_BACKUP_DIR", ROOT / "backups")))
    parser.add_argument("--keep-days", type=int, default=int(os.getenv("CAREERADAPT_BACKUP_KEEP_DAYS", "14")))
    parser.add_argument("--every-hours", type=float, default=0, help="keep running and back up at this interval")
    parser.add_argument("--verify", type=Path, help="check an existing backup folder and exit")
    parser.add_argument("--restore", type=Path, help="write a verified backup back over the live data (stop the server first)")
    parser.add_argument("--yes", action="store_true", help="confirm --restore")
    args = parser.parse_args(argv)
    if args.restore:
        if not args.yes:
            print("Restoring replaces the current data. Stop the server, then run again with --yes.", file=sys.stderr)
            return 2
        try:
            safety = restore(args.restore, args.dest)
        except Exception as error:  # noqa: BLE001
            print(f"[restore] FAILED: {error}", file=sys.stderr)
            return 1
        print(f"[restore] {args.restore} restored; the data it replaced is saved in {safety}")
        return 0
    if args.verify:
        problems = verify(args.verify)
        print("OK: backup can be restored" if not problems else "\n".join(problems))
        return 0 if not problems else 1
    while True:
        status = 0
        try:
            folder = backup(args.dest)
            removed = prune(args.dest, args.keep_days)
            print(f"[backup] {folder} ok; removed {len(removed)} old backup(s)", flush=True)
        except Exception as error:  # noqa: BLE001 - report and keep the schedule going
            print(f"[backup] FAILED: {error}", file=sys.stderr, flush=True)
            status = 1
        if not args.every_hours:
            return status
        time.sleep(args.every_hours * 3600)


if __name__ == "__main__":
    sys.exit(main())
