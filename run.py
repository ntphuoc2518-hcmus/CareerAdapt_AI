"""CareerAdapt AI - Unified System Launcher & Server Orchestrator.

Starts the FastAPI Backend and launches the interactive Frontend in the default browser.
Author: Principal Software Architect & Senior AI Engineer
Subject: Computational Thinking (Tư Duy Tính Toán - HCMUS)
"""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

# Ensure UTF-8 output on Windows terminal
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Add project root to sys.path
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import uvicorn

from backend import config  # loads .env, so HOST and PORT below can come from it

# HOST and PORT come from .env or the environment (see .env.example); the defaults keep the server on this computer.
HOST = os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1"
PORT = int(os.getenv("PORT", "8000"))
# Listening on every interface is still reached locally through 127.0.0.1.
LOCAL_HOST = "127.0.0.1" if HOST in {"0.0.0.0", "::"} else HOST
_PUB = urlsplit(config.PUBLIC_URL) if config.PUBLIC_URL else None
BASE_URL = config.PUBLIC_URL if (_PUB and _PUB.scheme == "http" and _PUB.hostname in {"localhost", "127.0.0.1"} and (_PUB.port or 80) == PORT) else f"http://{LOCAL_HOST}:{PORT}"


def _can_bind(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def _is_careeradapt_running(base_url: str) -> bool:
    try:
        with urlopen(f"{base_url}/health", timeout=1.5) as response:
            if response.status != 200:
                return False
            data = json.loads(response.read().decode("utf-8"))
            return isinstance(data, dict) and data.get("service") == "CareerAdapt AI Backend"
    except (OSError, URLError, ValueError):
        return False


def _listening_pids(port: int) -> list[int]:
    pids: set[int] = set()
    self_pid = os.getpid()
    if os.name == "nt":
        proc = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, check=False)
        for line in proc.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[0].upper() == "TCP" and parts[1].endswith(f":{port}") and (parts[3].upper() == "LISTENING" or parts[2].endswith(":0")):
                if parts[-1].isdigit() and int(parts[-1]) != self_pid:
                    pids.add(int(parts[-1]))
    else:
        proc = subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True, check=False)
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.isdigit() and int(line) != self_pid:
                pids.add(int(line))
    return sorted(pids)


def ensure_port_available(host: str, local_host: str, port: int, base_url: str) -> bool:
    if _can_bind(host, port):
        return True
    if _is_careeradapt_running(base_url):
        pids = _listening_pids(port)
        if pids:
            print(f"\n[INFO] Phát hiện tiến trình CareerAdapt AI cũ đang giữ cổng {port} (PID {', '.join(map(str, pids))}); đang dừng phiên cũ để khởi động lại...")
            for pid in pids:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=5, check=False)
                else:
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
            for _ in range(25):
                if _can_bind(host, port):
                    return True
                time.sleep(0.2)
    print(f"\n[ERROR] Cổng {port} trên {host} ({local_host}:{port}) đang được một ứng dụng khác sử dụng.")
    print(f"        Hãy đóng tiến trình đang giữ cổng {port} hoặc chạy với biến môi trường PORT khác (ví dụ PORT=8001).\n")
    return False


def open_browser_delayed():
    """Open the UI only after FastAPI is responding to health checks."""
    app_url = f"{BASE_URL}/login"
    health_url = f"{BASE_URL}/health"
    for _ in range(60):
        try:
            with urlopen(health_url, timeout=1) as response:
                if response.status == 200:
                    break
        except (OSError, URLError):
            time.sleep(0.5)
    else:
        print("\n[WARN] May chu chua san sang sau 30 giay.")
        print(f"       Hay mo thu cong: {app_url}\n")
        return

    print(f"\n[OK] Đang mở trang đăng nhập CareerAdapt AI:")
    print(f"     -> {app_url}\n")
    if not webbrowser.open(app_url):
        print("[WARN] Khong mo duoc trinh duyet mac dinh. Hay sao chep URL o tren.\n")


def main():
    print("=" * 80)
    print("   CAREERADAPT AI - PHÁT TRIỂN NĂNG LỰC DATA ANALYST CÓ BẰNG CHỨNG")
    print("=" * 80)
    print(f"\n[INFO] Đang khởi động máy chủ trên {BASE_URL} ...")
    print(f"       - Trang đăng nhập:  {BASE_URL}/login")
    print(f"       - Tài liệu API:     {BASE_URL}/docs")
    print(f"       - Kiểm tra máy chủ: {BASE_URL}/health")
    print("=" * 80)

    if not ensure_port_available(HOST, LOCAL_HOST, PORT, BASE_URL):
        sys.exit(1)

    # Launch browser in a background thread (CAREERADAPT_OPEN_BROWSER=false skips it, e.g. on a server).
    if os.getenv("CAREERADAPT_OPEN_BROWSER", "true").strip().lower() not in {"0", "false", "no"}:
        threading.Thread(target=open_browser_delayed, daemon=True).start()

    # Run uvicorn server
    # Only the listed proxies may set X-Forwarded-For; login limits then count the real client address.
    # CAREERADAPT_WORKERS > 1 starts that many server processes on the same database (5.34). They share
    # learner data through SQLite: each request takes the learner's lock and reloads what another process changed.
    workers = max(1, int(os.getenv("CAREERADAPT_WORKERS", "1")))
    if workers > 1:
        print(f"[INFO] Chạy {workers} tiến trình máy chủ dùng chung cơ sở dữ liệu.")
    uvicorn.run("backend.main:app", host=HOST, port=PORT, log_level="info", proxy_headers=True, forwarded_allow_ips=config.TRUSTED_PROXIES, workers=workers)


if __name__ == "__main__":
    main()
