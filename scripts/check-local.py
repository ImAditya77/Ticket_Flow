"""Run the Windows integration suite on a fresh, temporary native MySQL schema."""
import argparse
import os
import socket
import time
from pathlib import Path
import secrets
import subprocess
import sys
from datetime import UTC, datetime

import httpx
import pymysql
from dotenv import dotenv_values


def local_demo(root, logs, env):
    # Reserve distinct loopback ports without disturbing the development servers.
    with socket.socket() as api, socket.socket() as web:
        api.bind(("127.0.0.1", 0))
        web.bind(("127.0.0.1", 0))
        api_port, web_port = str(api.getsockname()[1]), str(web.getsockname()[1])
    origin = f"http://127.0.0.1:{web_port}"
    env = dict(env, API_TARGET=f"http://127.0.0.1:{api_port}", WEB_ORIGIN=origin)
    commands = [
        ("backend", [sys.executable, "-m", "uvicorn", "app.main:app", "--port", api_port]),
        ("frontend", ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1",
                      "--port", web_port, "--strictPort"]),
    ]
    services = []
    with (logs / "demo.log").open("w") as log:
        try:
            for folder, command in commands:
                services.append(subprocess.Popen(command, cwd=root / folder, env=env,
                                                 stdout=log, stderr=subprocess.STDOUT))
            with httpx.Client(trust_env=False, timeout=2) as client:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if any(service.poll() is not None for service in services):
                        raise RuntimeError(f"Demo startup failed. See {log.name}")
                    try:
                        if client.get(origin + "/api/ready").status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.3)
                else:
                    raise TimeoutError(f"Demo did not become ready. See {log.name}")
            subprocess.run([sys.executable, "-m", "tests.smoke", origin], cwd=root / "backend",
                           env=env, check=True, timeout=90)
        finally:
            for service in reversed(services):
                if service.poll() is None:
                    service.kill()
                service.wait()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", help="Also run booking through admission via Vite")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    config = dotenv_values(root / ".env")
    if (config.get("MYSQL_HOST"), config.get("MYSQL_PORT"), config.get("MYSQL_USER")) != (
            "127.0.0.1", "3307", "ticketflow"):
        raise SystemExit("Expected the native configuration created by init-local.py")
    schema = "tf" + secrets.token_hex(8) + "_test"
    logs = root / ".local" / "checks" / schema
    logs.mkdir(parents=True)
    print(logs, flush=True)
    env = dict(os.environ, MYSQL_DATABASE=schema, MYSQL_HOST="127.0.0.1", MYSQL_PORT="3307",
               MYSQL_USER="ticketflow", MYSQL_PASSWORD=config["MYSQL_PASSWORD"],
               JWT_SECRET=secrets.token_hex(32), PYTHONPATH=str(root / "backend"))
    env.pop("MYSQL_ROOT_PASSWORD", None)
    env.pop("TICKETFLOW_DEMO_PASSWORD", None)

    def run(module, *args, cwd=root / "backend"):
        command = [sys.executable, "-m", module, *args]
        with (logs / "checks.log").open("a", encoding="utf-8") as log:
            print(datetime.now(UTC).isoformat(), *command[1:], file=log, flush=True)
            process = subprocess.run(command, cwd=cwd, env=env, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True)
            print(process.stdout, file=log)
            print(process.stdout, flush=True)
            process.check_returncode()

    with pymysql.connect(host="127.0.0.1", port=3307, user="root",
                         password=config["MYSQL_ROOT_PASSWORD"]) as connection, connection.cursor() as cursor:
        # No IF NOT EXISTS. Only clean up a schema this invocation just created.
        cursor.execute(f"CREATE DATABASE `{schema}` CHARACTER SET utf8mb4")
        try:
            cursor.execute(f"GRANT ALL ON `{schema}`.* TO 'ticketflow'@'127.0.0.1'")
            run("pip", "check")
            run("alembic", "upgrade", "head")
            run("alembic", "current", "--check-heads")
            run("alembic", "check")
            run("app.seed")
            run("app.seed")
            run("pytest", "-q", "--junitxml", str(logs / "tests.xml"))
            run("tests.race", cwd=logs)
            if args.demo:
                local_demo(root, logs, env)
        finally:
            try:
                cursor.execute(f"REVOKE ALL ON `{schema}`.* FROM 'ticketflow'@'127.0.0.1'")
            finally:
                cursor.execute(f"DROP DATABASE `{schema}`")


if __name__ == "__main__":
    main()
