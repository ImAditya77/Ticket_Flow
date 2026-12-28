"""Allow a sleeping or freshly provisioned database to start before migration."""
import time

from sqlalchemy.exc import OperationalError

from .database import check_database

if __name__ == "__main__":
    deadline = time.monotonic() + 90
    while True:
        try:
            check_database()
            break
        except OperationalError:
            if time.monotonic() >= deadline:
                raise
            print("Waiting for MySQL")
            time.sleep(3)
