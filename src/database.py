from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

from src.db_config import SQLALCHEMY_DATABASE_URL

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args=(
        {"check_same_thread": False}
        if SQLALCHEMY_DATABASE_URL.startswith("sqlite")
        else {}
    ),
    hide_parameters=True,  # an error text would quote passwords
)

# the tests open their sessions with these too: both change when rows are written and read
SESSION_OPTIONS = dict(autocommit=False, autoflush=False, expire_on_commit=False)
SessionLocal = sessionmaker(**SESSION_OPTIONS, bind=engine)


class GetDB:  # Context Manager
    def __init__(self):
        self.db = SessionLocal()

    def __enter__(self):
        return self.db

    def __exit__(self, exc_type, exc_value, traceback):
        self.db.close()


def get_db():  # Dependency
    with GetDB() as db:
        yield db


Base = declarative_base()
