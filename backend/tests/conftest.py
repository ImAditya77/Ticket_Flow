import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
for key in ("MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_DATABASE"):
    os.environ.setdefault(key, "test")
