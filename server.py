from __future__ import annotations

import os
import secrets
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from app.settings import feature_enabled, internal_token, service_enabled, service_port, service_public_url


ROOT_DIR = Path(__file__).resolve().parent
FRONTEND_PORT = service_port("frontend")
BACKEND_PORT = service_port("backend")
DB_PORT = service_port("db")
FRONTEND_URL = service_public_url("frontend")
BACKEND_URL = service_public_url("backend")
DB_URL = service_public_url("db")
STARTUP_TIMEOUT_SECONDS = 25
LOCAL_HTTP_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def wait_for_health(url: str, timeout_seconds: int = STARTUP_TIMEOUT_SECONDS) -> None:
    deadline = time.time() + timeout_seconds
    last_error: Exception | None = None
    while time.time() < deadline:
        try:
            with LOCAL_HTTP_OPENER.open(url, timeout=2) as response:
                if 200 <= int(response.status) < 500:
                    return
        except (urllib.error.URLError, TimeoutError, ConnectionResetError) as exc:
            last_error = exc
            time.sleep(0.35)
            continue
        time.sleep(0.2)
    raise RuntimeError(f"service_start_timeout:{url}") from last_error


def terminate_process(process: subprocess.Popen[bytes] | subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=6)
        return
    except subprocess.TimeoutExpired:
        pass
    process.kill()
    process.wait(timeout=3)


def spawn_service(module_name: str, extra_env: dict[str, str]) -> subprocess.Popen[str]:
    env = os.environ.copy()
    env.update(extra_env)
    env.setdefault("PYTHONUNBUFFERED", "1")
    return subprocess.Popen(
        [sys.executable, "-m", module_name],
        cwd=ROOT_DIR,
        env=env,
        text=True,
    )


def main() -> None:
    shared_internal_token = internal_token() or secrets.token_hex(24)
    shared_env = {
        "EAO_INTERNAL_TOKEN": shared_internal_token,
        "EAO_BACKEND_PUBLIC_URL": BACKEND_URL,
        "EAO_FRONTEND_PUBLIC_URL": FRONTEND_URL,
        "FRONTEND_PORT": str(FRONTEND_PORT),
        "BACKEND_PORT": str(BACKEND_PORT),
        "DB_PORT": str(DB_PORT),
    }
    db_service_is_enabled = service_enabled("db") and feature_enabled("db_service", True)
    if db_service_is_enabled:
        shared_env["EAO_DB_SERVICE_URL"] = DB_URL

    processes: list[subprocess.Popen[str]] = []
    try:
        if db_service_is_enabled:
            db_process = spawn_service("app.db_service", shared_env)
            processes.append(db_process)
            wait_for_health(f"{DB_URL}/health")

        if service_enabled("backend"):
            backend_process = spawn_service("app.backend_service", shared_env)
            processes.append(backend_process)
            wait_for_health(f"{BACKEND_URL}/health")

        if service_enabled("frontend"):
            frontend_process = spawn_service("app.frontend_service", shared_env)
            processes.append(frontend_process)
            wait_for_health(f"{FRONTEND_URL}/health")

        if service_enabled("frontend"):
            print(f"Frontend: {FRONTEND_URL}")
        if service_enabled("backend"):
            print(f"Backend:  {BACKEND_URL}")
        if db_service_is_enabled:
            print(f"DB API:   {DB_URL}")
        if not processes:
            raise RuntimeError("no_services_enabled")

        while True:
            for process in processes:
                exit_code = process.poll()
                if exit_code is not None:
                    raise RuntimeError(f"service_stopped:{process.args}:{exit_code}")
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for process in reversed(processes):
            terminate_process(process)


if __name__ == "__main__":
    if sys.platform == "win32":
        signal.signal(signal.SIGINT, signal.default_int_handler)
    main()
