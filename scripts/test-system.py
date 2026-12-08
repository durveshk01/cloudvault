"""Run web lifecycle tests on a migrated disposable database and real filesystem storage."""

import hashlib
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

import httpx

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


@contextmanager
def server(command, cwd, env, url):
    address = urlsplit(url)
    try:
        with socket.create_server((address.hostname, address.port)):
            pass
    except OSError as error:
        raise RuntimeError(f"Test server port {address.port} is unavailable. Choose an unused port.") from error
    process = subprocess.Popen(command, cwd=cwd, env=env)
    try:
        for _ in range(120):
            if process.poll() is not None:
                raise RuntimeError(f"Server exited before {url} was ready")
            try:
                with urlopen(url, timeout=1) as response:
                    if response.status == 200:
                        break
            except (URLError, TimeoutError):
                pass
            time.sleep(0.5)
        else:
            raise RuntimeError(f"Timed out waiting for {url}")
        yield process
    finally:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main():
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Install Node 22 or later")
    with tempfile.TemporaryDirectory() as temporary, ExitStack() as stack:
        path = Path(temporary)
        api_port = str(int(os.environ.get("CLOUDVAULT_TEST_API_PORT", "8000")))
        web_port = str(int(os.environ.get("CLOUDVAULT_TEST_WEB_PORT", "3101")))
        api_origin = f"http://127.0.0.1:{api_port}"
        origin = f"http://127.0.0.1:{web_port}"
        env = dict(os.environ, ENVIRONMENT="test", DATABASE_URL=os.environ.get("CLOUDVAULT_TEST_DATABASE_URL") or f"sqlite:///{(path / 'vault.db').as_posix()}",
                   STORAGE_BACKEND="local", LOCAL_STORAGE_PATH=str(path / "objects"), FRONTEND_URL=origin,
                   CORS_ORIGINS=origin, COOKIE_SECURE="false", SEED_DEMO="false", RATE_LIMIT_ENABLED="true",
                   CLOUDVAULT_TEST_URL=origin, PORT=web_port, HOSTNAME="127.0.0.1", MAINTENANCE_INTERVAL_SECONDS="0")
        backend = ROOT / "backend"
        subprocess.run([sys.executable, "-m", "app.scripts.migrate"], cwd=backend, env=env, check=True)
        api = [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", api_port, "--no-access-log"]
        credentials = {"email": f"restart-{uuid.uuid4().hex}@example.com", "password": "Cv9!" + secrets.token_hex(16)}
        contents = secrets.token_bytes(8192)
        with server(api, backend, env, api_origin + "/health/ready"):
            stack.enter_context(server([node, ".next/standalone/server.js"], FRONTEND, env, origin + "/login"))
            subprocess.run([node, str(ROOT / "scripts/check-deployment.mjs"), "--frontend", origin,
                            "--backend", api_origin], check=True)

            with httpx.Client(base_url=origin, headers={"Origin": origin}) as client:
                account = client.post("/api/auth/register", json={**credentials, "full_name": "Restart Test",
                                                                  "confirm_password": credentials["password"]})
                account.raise_for_status()
                client.post("/api/auth/login", json=credentials).raise_for_status()
                uploaded = client.post("/api/files/upload", files={"file": ("persist.bin", contents)})
                uploaded.raise_for_status()
                file_id = uploaded.json()["id"]
        with server(api, backend, env, api_origin + "/health/ready"), httpx.Client(
            base_url=origin, headers={"Origin": origin},
        ) as client:
            client.post("/api/auth/login", json=credentials).raise_for_status()
            saved = client.get(f"/api/files/{file_id}/download")
            saved.raise_for_status()
            assert saved.content == contents
            assert saved.headers["X-Content-SHA256"] == hashlib.sha256(contents).hexdigest()
            client.request("DELETE", "/api/users/me", json={"current_password": credentials["password"]}).raise_for_status()
            print("PASS account and 8192-byte file persisted across a backend process restart")

        # The browser workload gets its own rate window after the independent restart probe.
        with server(api, backend, env, api_origin + "/health/ready"):
            subprocess.run([node, "node_modules/@playwright/test/cli.js", "test", "--config=lifecycle.config.ts"],
                           cwd=FRONTEND, env=env, check=True)


if __name__ == "__main__":
    main()
