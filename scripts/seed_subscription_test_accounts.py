"""Idempotent script to seed local test accounts & sample links for QA testing
of subscription headers (modern apps) and legacy top-of-list Persian status configs.

Run:
    .\.venv\Scripts\python.exe scripts\seed_subscription_test_accounts.py
"""

import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.accounts.models import Account
from src.database import SessionLocal
from src.inbounds.models import InboundLink
from src.inbounds.schemas import (
    InboundFingerPrint,
    InboundNetwork,
    InboundSecurity,
    InboundType,
)
from src.subscription.service import (
    build_legacy_status_remark,
    build_subscription_headers,
)

GB = 1024**3
MB = 1024**2

SAMPLE_LINKS = [
    {
        "inbound_id": 2,
        "remark": "🇩🇪 Germany Test 1",
        "port": 443,
        "domain": "de1.test.local",
        "host": "de1.test.local",
        "sni": "de1.test.local",
        "address": "de1.test.local",
        "path": "/ws",
        "enable": True,
        "develop": False,
        "finger_print": InboundFingerPrint.chrome.value,
        "security": InboundSecurity.tls.value,
        "network": InboundNetwork.ws.value,
        "type": InboundType.VLESS.value,
    },
    {
        "inbound_id": 2,
        "remark": "🇹🇷 Turkey Test 2",
        "port": 443,
        "domain": "tr1.test.local",
        "host": "tr1.test.local",
        "sni": "tr1.test.local",
        "address": "tr1.test.local",
        "path": "/ws",
        "enable": True,
        "develop": False,
        "finger_print": InboundFingerPrint.chrome.value,
        "security": InboundSecurity.tls.value,
        "network": InboundNetwork.ws.value,
        "type": InboundType.VLESS.value,
    },
]


def _build_test_accounts(now_utc: datetime):
    return [
        {
            "case": "1. Active Normal (12.5/50GB, 14 days left)",
            "uuid": "aaaaaaaa-1111-4111-8111-000000000001",
            "email": "qa_active_normal@elora.local",
            "user_title": "الورا عادی ۵۰گیگ",
            "service_title": "Elora 50GB",
            "enable": True,
            "used_traffic": int(12.5 * GB),
            "data_limit": 50 * GB,
            "expired_at": now_utc + timedelta(days=14),
        },
        {
            "case": "2. Expiring Soon (<24h, 500MB/50GB)",
            "uuid": "aaaaaaaa-1111-4111-8111-000000000002",
            "email": "qa_expiring_soon@elora.local",
            "user_title": "الورا رو به اتمام",
            "service_title": "Elora 50GB",
            "enable": True,
            "used_traffic": 500 * MB,
            "data_limit": 50 * GB,
            "expired_at": now_utc + timedelta(hours=5),
        },
        {
            "case": "3. Unlimited Traffic (10GB used, 30 days left)",
            "uuid": "aaaaaaaa-1111-4111-8111-000000000003",
            "email": "qa_unlimited_traffic@elora.local",
            "user_title": "الورا نامحدود حجم",
            "service_title": "Elora Unlimited",
            "enable": True,
            "used_traffic": 10 * GB,
            "data_limit": 0,
            "expired_at": now_utc + timedelta(days=30),
        },
        {
            "case": "4. Unlimited Time (0/20GB, no expiry)",
            "uuid": "aaaaaaaa-1111-4111-8111-000000000004",
            "email": "qa_unlimited_time@elora.local",
            "user_title": "الورا بدون تاریخ انقضا",
            "service_title": "Elora 20GB",
            "enable": True,
            "used_traffic": 0,
            "data_limit": 20 * GB,
            "expired_at": None,
        },
        {
            "case": "5. Expired Account (expired 1 day ago)",
            "uuid": "aaaaaaaa-1111-4111-8111-000000000005",
            "email": "qa_expired@elora.local",
            "user_title": "الورا منقضی",
            "service_title": "Elora 50GB",
            "enable": True,
            "used_traffic": int(12.5 * GB),
            "data_limit": 50 * GB,
            "expired_at": now_utc - timedelta(days=1),
        },
        {
            "case": "6. Traffic Depleted (50/50GB, 10 days left)",
            "uuid": "aaaaaaaa-1111-4111-8111-000000000006",
            "email": "qa_depleted@elora.local",
            "user_title": "الورا اتمام حجم",
            "service_title": "Elora 50GB",
            "enable": True,
            "used_traffic": 50 * GB,
            "data_limit": 50 * GB,
            "expired_at": now_utc + timedelta(days=10),
        },
        {
            "case": "7. Disabled Account (enable=False)",
            "uuid": "aaaaaaaa-1111-4111-8111-000000000007",
            "email": "qa_disabled@elora.local",
            "user_title": "الورا غیرفعال",
            "service_title": "Elora 50GB",
            "enable": False,
            "used_traffic": int(12.5 * GB),
            "data_limit": 50 * GB,
            "expired_at": now_utc + timedelta(days=10),
        },
    ]


def seed():
    db = SessionLocal()
    now_utc = datetime.utcnow().replace(microsecond=0)
    try:
        # 1. Ensure sample links exist so VPN apps see real nodes
        if db.query(InboundLink).count() == 0:
            for link in SAMPLE_LINKS:
                db.add(InboundLink(**link))
            db.commit()

        # 2. Upsert the 7 QA test accounts
        results = []
        for item in _build_test_accounts(now_utc):
            acc = db.query(Account).filter(Account.uuid == item["uuid"]).first()
            if not acc:
                acc = Account(
                    user_id=1,
                    host_zone_id=1,
                    uuid=item["uuid"],
                    email=item["email"],
                )
                db.add(acc)

            acc.user_title = item["user_title"]
            acc.service_title = item["service_title"]
            acc.enable = item["enable"]
            acc.used_traffic = item["used_traffic"]
            acc.data_limit = item["data_limit"]
            acc.expired_at = item["expired_at"]
            db.commit()
            db.refresh(acc)

            headers = build_subscription_headers(acc)
            remark = build_legacy_status_remark(acc)
            results.append((item["case"], acc, headers, remark))

        for case_name, acc, headers, remark in results:
            print(f"=== {case_name} ===")
            print(f"URL:        http://localhost:8000/api/sub/{acc.uuid}")
            print(
                f"Legacy URL: http://localhost:8000/api/sub/{acc.uuid}?plain=true&info=true"
            )
            print(
                f"Header:     Subscription-Userinfo: {headers['Subscription-Userinfo']}"
            )
            print(f"Title:      {acc.user_title}")
            print(f"Legacy Top: {remark} (len={len(remark)})")
            print()
    finally:
        db.close()


if __name__ == "__main__":
    seed()
