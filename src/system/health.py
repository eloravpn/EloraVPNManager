from functools import lru_cache
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.logger import logger

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def _head() -> str:
    """The newest migration in the code. Absolute paths: the folder may differ."""
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option(
        "script_location", str(ROOT / "src/migration/alembic").replace("%", "%%")
    )
    return ScriptDirectory.from_config(config).get_current_head()


def is_healthy(db: Session) -> bool:
    """The database answers and is at the migration this code needs."""
    try:
        found = db.execute(text("SELECT version_num FROM alembic_version")).scalars()
        return list(found) == [_head()]
    except Exception as error:
        # one line: anyone can call this, and a traceback each time floods the log
        logger.error("Health check failed: %s", type(error).__name__)
        return False
