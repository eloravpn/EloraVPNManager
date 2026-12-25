"""Waits until the database answers, or says which one did not.

It does not import the app: that would read settings from the same database.
"""

import os
import sys
import time
from typing import Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError


def wait(address: str, seconds: float) -> Optional[str]:
    """None once the database answers, else why it never did."""
    url = make_url(address)
    options = {"connect_timeout": 5} if url.drivername.startswith("postgresql") else {}
    engine = create_engine(url, connect_args=options)
    deadline = time.monotonic() + seconds
    while True:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return None
        except OperationalError as error:
            if time.monotonic() >= deadline:
                return (
                    f"Database {url.host}:{url.port}/{url.database} did not answer "
                    f"in {seconds:g} seconds: {error.orig}"
                )
        time.sleep(1)


if __name__ == "__main__":
    if not os.environ.get("SQLALCHEMY_DATABASE_URL"):
        sys.exit("SQLALCHEMY_DATABASE_URL is not set")
    sys.exit(
        wait(
            os.environ["SQLALCHEMY_DATABASE_URL"],
            float(os.environ.get("DB_WAIT_SECONDS", "60")),
        )
    )
