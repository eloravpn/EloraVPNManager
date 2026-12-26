"""Account create/modify input bounds, host-zone 404 and update_account assignment."""

import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from pydantic import ValidationError

import src.accounts.router as router
import src.accounts.service as service
from src.accounts.schemas import AccountModify, AccountResponse

VALID = dict(
    id=1,
    user_id=1,
    host_zone_id=2,
    uuid="u-1",
    email="abc123",
    enable=True,
    data_limit=10 * 1024**3,
    ip_limit=0,
    expired_at="2026-12-10T10:00:00.000Z",
)


class AccountModifyInputTest(unittest.TestCase):
    def test_valid_payload_stores_naive_utc(self):
        modify = AccountModify(**VALID)
        self.assertEqual(modify.expired_at, datetime(2026, 12, 10, 10, 0))
        self.assertIsNone(modify.expired_at.tzinfo)

    def test_offset_is_converted_to_utc(self):
        modify = AccountModify(**{**VALID, "expired_at": "2026-12-10T13:30:00+03:30"})
        self.assertEqual(modify.expired_at, datetime(2026, 12, 10, 10, 0))

    def test_unlimited_values_allowed(self):
        modify = AccountModify(
            **{**VALID, "data_limit": 0, "ip_limit": None, "expired_at": None}
        )
        self.assertEqual(modify.data_limit, 0)
        self.assertIsNone(modify.expired_at)

    def test_rejects_bad_values(self):
        for field, value in [
            ("data_limit", -1),
            ("ip_limit", -1),
            ("data_limit", 2**63),
            ("expired_at", "not a date"),
            ("expired_at", ""),
        ]:
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValidationError):
                    AccountModify(**{**VALID, field: value})

    def test_response_still_serializes_legacy_rows(self):
        AccountResponse(
            **{**VALID, "data_limit": -5, "expired_at": "legacy"},
            used_traffic=0,
            used_traffic_percent=0,
            created_at=datetime(2026, 1, 1),
            modified_at=datetime(2026, 1, 1),
            full_name="x",
            subscription_url="x",
        )


class AccountModifyRouteTest(unittest.TestCase):
    def test_unknown_host_zone_is_404(self):
        with (
            patch.object(router.service, "get_account", return_value=object()),
            patch.object(router, "get_host_zone", return_value=None),
        ):
            with self.assertRaises(HTTPException) as ctx:
                router.modify_account(
                    1, AccountModify(**VALID), db=MagicMock(), admin=None
                )
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertIn("2", ctx.exception.detail)


GB = 1024**3


def fake_account(id, data_limit, used_traffic, expired_at):
    return SimpleNamespace(
        id=id,
        user_id=1,
        host_zone_id=2,
        uuid=f"u-{id}",
        email=f"e-{id}",
        service_title=None,
        user_title=None,
        ip_limit=0,
        data_limit=data_limit,
        used_traffic=used_traffic,
        expired_at=expired_at,
        started_at=None,
        host_zone=SimpleNamespace(id=2),
        user=SimpleNamespace(id=1, full_name="x"),
    )


class BulkExtendTest(unittest.TestCase):
    def run_extend(self, accounts, extend_day, percent):
        saved = {}

        def capture(db, db_account, modify, db_host_zone):
            saved[db_account.id] = modify

        with (
            patch.object(
                router.service, "get_accounts", return_value=(accounts, len(accounts))
            ),
            patch.object(router.service, "update_account", side_effect=capture),
            patch.object(router, "create_notification") as self.notify,
            patch.object(router, "record"),
        ):
            router.bulk_extend_accounts(
                db=MagicMock(),
                admin=None,
                pre_message_text="",
                extend_day=extend_day,
                extend_data_limit_percent=percent,
            )
        return saved

    def test_days_only_keeps_data_limits(self):
        saved = self.run_extend(
            [fake_account(1, 50 * GB, 10 * GB, datetime(2026, 12, 1))], 7, 0
        )
        self.assertEqual(saved[1].data_limit, 50 * GB)
        self.assertEqual(saved[1].expired_at, datetime(2026, 12, 8))

    def test_no_expiry_stays_unlimited_and_does_not_leak(self):
        saved = self.run_extend(
            [
                fake_account(1, 0, 0, None),
                fake_account(2, 0, 0, datetime(2026, 12, 1)),
                fake_account(3, 0, 0, None),
            ],
            7,
            0,
        )
        # Unlimited time and data with only days requested: nothing to extend, nothing written.
        self.assertNotIn(1, saved)
        self.assertEqual(saved[2].expired_at, datetime(2026, 12, 8))
        self.assertNotIn(3, saved)

    def sent_text(self):
        return self.notify.call_args.kwargs["notification"].message

    def test_message_names_only_what_was_added(self):
        self.run_extend([fake_account(1, 50 * GB, 0, datetime(2026, 12, 1))], 7, 0)
        self.assertIn("7 روز", self.sent_text())
        self.assertNotIn("گیگابایت", self.sent_text())

        self.run_extend([fake_account(1, 50 * GB, 0, None)], 7, 10)
        self.assertIn("5 گیگابایت", self.sent_text())
        self.assertNotIn("روز", self.sent_text())

        self.run_extend([fake_account(1, 50 * GB, 0, datetime(2026, 12, 1))], 7, 10)
        self.assertIn("5 گیگابایت", self.sent_text())
        self.assertIn("7 روز", self.sent_text())

    def test_nothing_added_sends_nothing(self):
        # all data used, so a percent of what remains is zero
        used_up = fake_account(1, 50 * GB, 50 * GB, datetime(2026, 12, 1))
        self.assertEqual(self.run_extend([used_up], 0, 10), {})
        self.notify.assert_not_called()

    def test_both_zero_is_rejected(self):
        with self.assertRaises(HTTPException) as ctx:
            self.run_extend([fake_account(1, 50 * GB, 0, None)], 0, 0)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_started_at_is_kept(self):
        account = fake_account(1, 50 * GB, 0, datetime(2026, 12, 1))
        account.started_at = datetime(2026, 11, 1)
        saved = self.run_extend([account], 7, 0)
        self.assertEqual(saved[1].started_at, datetime(2026, 11, 1))

    def test_bad_legacy_row_is_skipped_not_fatal(self):
        bad = fake_account(1, -5, 0, datetime(2026, 12, 1))
        good = fake_account(2, 50 * GB, 0, datetime(2026, 12, 1))
        saved = self.run_extend([bad, good], 7, 0)
        self.assertNotIn(1, saved)
        self.assertEqual(saved[2].expired_at, datetime(2026, 12, 8))

    def test_percent_extends_remaining_and_never_shrinks(self):
        saved = self.run_extend(
            [
                fake_account(1, 50 * GB, 10 * GB, None),
                fake_account(2, 50 * GB, 60 * GB, None),
            ],
            0,
            10,
        )
        self.assertEqual(saved[1].data_limit, 54 * GB)
        # Over-used: remaining clamps to 0, so no extension and no "0 GB" notification.
        self.assertNotIn(2, saved)


class UpdateAccountTest(unittest.TestCase):
    def test_host_zone_id_is_an_int(self):
        db_account = SimpleNamespace(service_title=None)
        service.update_account(
            db=MagicMock(),
            db_account=db_account,
            modify=AccountModify(**VALID),
            db_host_zone=SimpleNamespace(id=7),
        )
        self.assertEqual(db_account.host_zone_id, 7)


if __name__ == "__main__":
    unittest.main()
