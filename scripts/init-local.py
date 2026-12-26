"""Prepare a private MySQL data directory for native Windows development."""
import secrets
import subprocess
from pathlib import Path

from dotenv import dotenv_values

root = Path(__file__).resolve().parents[1]
local = root / ".local"
data = local / "mysql"
if data.exists():
    raise SystemExit("Existing .local/mysql found. Start it using the README instructions.")

env = root / ".env"
if not env.exists():
    template = (root / ".env.example").read_text()
    with env.open("x") as output:
        output.write(template.replace("replace_with_random_password", secrets.token_hex(24))
                     .replace("replace_with_random_signing_key", secrets.token_hex(32))
                     .replace("replace_with_different_random_password", secrets.token_hex(24)))

config = dotenv_values(env)
password = config["MYSQL_PASSWORD"]
admin = config["MYSQL_ROOT_PASSWORD"]
if not all(p and p.isascii() and p.isalnum() and len(p) >= 16 for p in (password, admin)):
    raise SystemExit("Native setup needs alphanumeric passwords of at least 16 characters.")
if config["MYSQL_USER"] != "ticketflow" or config["MYSQL_DATABASE"] != "ticketflow":
    raise SystemExit("Native setup expects the default ticketflow database and user.")

local.mkdir(exist_ok=True)
sql = local / "bootstrap.sql"
sql.write_text(
    f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{admin}';\n"
    "CREATE DATABASE ticketflow CHARACTER SET utf8mb4;\n"
    f"CREATE USER 'ticketflow'@'127.0.0.1' IDENTIFIED BY '{password}';\n"
    "GRANT ALL ON ticketflow.* TO 'ticketflow'@'127.0.0.1';\n"
)
try:
    subprocess.run(["mysqld", "--no-defaults", "--initialize-insecure",
                    f"--datadir={data}", f"--init-file={sql}", "--console"], check=True)
finally:
    sql.unlink()
