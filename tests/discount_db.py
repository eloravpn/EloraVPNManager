"""In-memory SQLite engine for discount tests (explicit tables only)."""

import src.hosts.models as host_models
import src.referral.models as referral_models
import src.topup.flow as flow_models
from src.commerce.models import (
    Payment,
    PaymentAccount,
    service_host_zone,
)
from tests.referral_db import make_engine as referral_make_engine


def make_engine(extra_tables=()):
    return referral_make_engine(
        extra_tables=[
            Payment.__table__,
            PaymentAccount.__table__,
            flow_models.FlowState.__table__,
            host_models.HostZone.__table__,
            service_host_zone,
            *extra_tables,
        ]
    )
