import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, text

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

url = URL.create(
    "mysql+pymysql",
    username=os.environ["MYSQL_USER"],
    password=os.environ["MYSQL_PASSWORD"],
    host=os.getenv("MYSQL_HOST", "127.0.0.1"),
    port=int(os.getenv("MYSQL_PORT", "3307")),
    database=os.environ["MYSQL_DATABASE"],
    query={"charset": "utf8mb4"},
)
engine = create_engine(
    url, pool_pre_ping=True,
    connect_args={"connect_timeout": 3, "init_command": "SET time_zone = '+00:00'"},
)


def check_database():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1")).scalar_one()
