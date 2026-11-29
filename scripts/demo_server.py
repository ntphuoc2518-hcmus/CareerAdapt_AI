"""Run CareerAdapt AI for a presentation on a COPY of the data, so nothing done during a demo touches real data.

    python scripts/demo_server.py            # http://127.0.0.1:8765/login opens by itself
    python scripts/demo_server.py --port 8800 --no-browser
    python scripts/demo_server.py --data demo_data   # keep and reuse one copy (prepare accounts the day before)

What it does:
* copies data/careeradapt.sqlite3 and data/accounts.sqlite3 (read-only, SQLite online backup) into a new temporary
  folder, and points the server at the copies; the real files are only read;
* turns email sending off (confirmation and reset links are printed in this window instead) and does not require
  email confirmation, so a new demo account can sign in at once;
* keeps the AI settings from .env (LLM_PROVIDER, LLM_API_KEY), so the Assistant works as usual;
* deletes the copy when the server stops (Ctrl+C), unless --keep is given;
* with --data <folder>: the first run makes the copy in that folder, later runs reuse it and never delete it, so
  demo accounts prepared earlier are still there (the folder is git-ignored only if it is under backups/ or logs/,
  so keep it outside the project or delete it after the demo).
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def copy_database(source: Path, target: Path) -> None:
    if not source.exists():
        return
    live = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True, timeout=30)
    copy = sqlite3.connect(target)
    try:
        live.backup(copy)
    finally:
        copy.close()
        live.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="CareerAdapt AI demo on a copy of the data.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--keep", action="store_true", help="keep the copied data after stopping")
    parser.add_argument("--data", type=Path, help="a folder that holds (or will hold) one demo copy, kept and reused")
    args = parser.parse_args()

    if args.data:
        folder = args.data.resolve()
        if folder == DATA.resolve():
            print("--data không được là thư mục data/ thật.")
            return 2
        args.keep = True
        fresh = not (folder / "careeradapt.sqlite3").exists()
        folder.mkdir(parents=True, exist_ok=True)
    else:
        folder = Path(tempfile.mkdtemp(prefix="careeradapt-demo-"))
        fresh = True
    if fresh:
        for name in ("careeradapt.sqlite3", "accounts.sqlite3"):
            copy_database(DATA / name, folder / name)
        overrides = DATA / "question_bank_overrides_v1.json"
        if overrides.exists():
            shutil.copy2(overrides, folder / overrides.name)

    os.environ.update({
        "CAREERADAPT_DB": str(folder / "careeradapt.sqlite3"),
        "CAREERADAPT_ACCOUNTS_DB": str(folder / "accounts.sqlite3"),
        "CAREERADAPT_STATE_PATH": str(folder / "learner_state_v1.json"),
        "CAREERADAPT_QUESTION_BANK_OVERRIDES_PATH": str(folder / "question_bank_overrides_v1.json"),
        "CAREERADAPT_ENV": "development",
        # No real email during a demo: links are printed here, and new accounts sign in without confirming.
        "CAREERADAPT_SMTP_HOST": "",
        "CAREERADAPT_REQUIRE_EMAIL_VERIFICATION": "false",
        "CAREERADAPT_PUBLIC_URL": f"http://127.0.0.1:{args.port}",
        "CAREERADAPT_AUTO_LINK_CHECK": "false",
        "CAREERADAPT_LOG_DIR": "",
    })
    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)

    print("=" * 72)
    print(" CareerAdapt AI - DEMO trên BẢN SAO dữ liệu (dữ liệu thật không bị thay đổi)")
    print(f" Bản sao: {folder}{'' if fresh else '  (dùng lại bản sao đã có)'}")
    print(f" Mở: http://127.0.0.1:{args.port}/login   ·   Dừng: Ctrl+C")
    print(" Email không được gửi; liên kết xác nhận hoặc đặt lại mật khẩu sẽ in ra ở cửa sổ này.")
    print("=" * 72, flush=True)

    if not args.no_browser:
        def open_when_ready() -> None:
            for _ in range(120):
                try:
                    with urlopen(f"http://127.0.0.1:{args.port}/health", timeout=1):
                        break
                except OSError:
                    time.sleep(0.5)
            webbrowser.open(f"http://127.0.0.1:{args.port}/login")
        threading.Thread(target=open_when_ready, daemon=True).start()

    import uvicorn

    try:
        uvicorn.run("backend.main:app", host="127.0.0.1", port=args.port, log_level="warning")
    finally:
        if args.keep:
            print(f"Đã giữ bản sao dữ liệu demo tại: {folder}")
        else:
            shutil.rmtree(folder, ignore_errors=True)
            print("Đã xóa bản sao dữ liệu demo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
