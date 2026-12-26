import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
os.environ["JWT_SECRET"] = secrets.token_hex(32)
os.environ["WEB_ORIGIN"] = "http://127.0.0.1:5173"
for key in ("MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_DATABASE"):
    os.environ.setdefault(key, "test")
