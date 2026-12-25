"""Shared in-memory SQLite engine for top-up tests.

Creates only the tables the top-up feature touches: the shared metadata
includes a PostgreSQL JSONB column (notification.keyboard) that SQLite
cannot create.
"""

from sqlalchemy import create_engine

import src.activity.models as activity_models
import src.commerce.models as commerce_models
import src.topup.audit as audit_models
import src.topup.flow as flow_models
import src.users.models as user_models
from src.database import Base, SessionLocal

# What a test forgets to replace must not reach the database named in .env.
SessionLocal.configure(bind=create_engine("sqlite://"))

TOPUP_TABLES = [
    user_models.User.__table__,
    commerce_models.Payment.__table__,
    commerce_models.PaymentAccount.__table__,
    commerce_models.Transaction.__table__,
    flow_models.FlowState.__table__,
    audit_models.BonusAuditLog.__table__,
    activity_models.ActivityLog.__table__,
]


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=TOPUP_TABLES)
    return engine
