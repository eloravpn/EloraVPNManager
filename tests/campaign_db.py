"""Shared in-memory SQLite engine for campaign tests.

notification.keyboard is JSONB, which SQLite cannot compile. The shim
below renders JSONB as JSON for SQLite only; PostgreSQL is unchanged.
"""

from sqlalchemy import create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB

import src.accounts.models as account_models
import src.commerce.models as commerce_models
import src.users.models as user_models
from src.campaign.models import Campaign
from src.database import Base
from src.notification.models import Notification


@compiles(JSONB, "sqlite")
def _jsonb_as_json(type_, compiler, **kw):
    return "JSON"


def make_engine(extra_tables=()):
    engine = create_engine("sqlite:///:memory:")
    tables = [
        user_models.User.__table__,
        account_models.Account.__table__,
        commerce_models.Order.__table__,
        commerce_models.Service.__table__,
        Campaign.__table__,
        Notification.__table__,
    ] + list(extra_tables)
    Base.metadata.create_all(engine, tables=tables)
    return engine
