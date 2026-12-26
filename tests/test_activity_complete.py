"""Nothing that changes data may be added without deciding what the activity log keeps of it.

A new route or job fails here until it is listed: with the actions it records, or with
the reason why it records nothing.
"""

import ast
import glob
import os
import unittest
from unittest.mock import patch

from src.activity.actions import BOT_ACTIONS, EVENTS

KNOWN = set(EVENTS) | set(BOT_ACTIONS)

# ROUTES and JOBS: a tuple of actions, or a string with the reason for none.
ROUTES = {
    ("POST", "/api/hosts/"): (
        "host.created",
        "host.copied",
        "inbound.created",
        "inbound.accounts_off",
    ),
    ("PUT", "/api/hosts/{host_id}"): (
        "host.edited",
        "inbound.created",
        "inbound.edited",
        "inbound.deleted",
        "inbound.clients_deleted",
        "inbound.accounts_off",
    ),
    ("DELETE", "/api/hosts/{host_id}"): ("host.deleted", "inbound.clients_deleted"),
    ("POST", "/api/host-zones/"): ("zone.created",),
    ("PUT", "/api/host-zones/{host_zone_id}"): ("zone.edited",),
    ("DELETE", "/api/host-zones/{host_zone_id}"): ("zone.deleted",),
    ("POST", "/api/admin/token"): ("admin.signed_in",),
    ("PUT", "/api/admin/me"): "kept in the admins' own activity",
    ("POST", "/api/admin/me/password"): "kept in the admins' own activity",
    ("POST", "/api/admin/me/sign-out-everywhere"): "kept in the admins' own activity",
    ("POST", "/api/admin/me/telegram-link"): "kept in the admins' own activity",
    ("DELETE", "/api/admin/me/telegram-link"): "kept in the admins' own activity",
    ("POST", "/api/admins/"): "kept in the admins' own activity",
    ("PUT", "/api/admins/{admin_id}"): "kept in the admins' own activity",
    (
        "POST",
        "/api/admins/{admin_id}/reset-password",
    ): "kept in the admins' own activity",
    (
        "POST",
        "/api/admins/{admin_id}/telegram-link",
    ): "kept in the admins' own activity",
    (
        "DELETE",
        "/api/admins/{admin_id}/telegram-link",
    ): "kept in the admins' own activity",
    ("POST", "/api/users/"): ("customer.registered",),
    ("PUT", "/api/users/{user_id}"): (
        "customer.edited",
        "customer.banned",
        "customer.unbanned",
    ),
    ("DELETE", "/api/users/{user_id}"): ("customer.deleted",),
    ("PUT", "/api/accounts/bulk_extend"): ("account.extended",),
    ("POST", "/api/accounts/{account_id}/reset_traffic"): ("account.traffic_reset",),
    ("POST", "/api/accounts/"): ("account.created",),
    ("PUT", "/api/accounts/{account_id}"): (
        "account.edited",
        "account.enabled",
        "account.disabled",
    ),
    ("DELETE", "/api/accounts/{account_id}"): ("account.deleted",),
    ("PUT", "/api/inbounds/{inbound_id}"): ("inbound.edited", "inbound.accounts_off"),
    ("DELETE", "/api/inbounds/{inbound_id}"): (
        "inbound.deleted",
        "inbound.clients_deleted",
    ),
    ("POST", "/api/inbound-links/"): ("inbound_link.created",),
    ("PUT", "/api/inbound-links/{link_id}"): ("inbound_link.edited",),
    ("DELETE", "/api/inbound-links/{link_id}"): ("inbound_link.deleted",),
    ("POST", "/api/inbound-links/switch"): ("inbound_link.switched",),
    ("POST", "/api/inbound-links/{link_id}/copy"): ("inbound_link.copied",),
    ("POST", "/api/orders/"): ("order.created", "order.paid"),
    ("PUT", "/api/orders/{order_id}"): ("order.edited",),
    ("POST", "/api/orders/{order_id}/pay"): ("order.paid", "payment.paid"),
    ("POST", "/api/orders/{order_id}/complete"): ("order.completed",),
    ("POST", "/api/orders/{order_id}/refund"): ("order.refunded", "account.disabled"),
    ("POST", "/api/orders/{order_id}/cancel"): ("order.canceled",),
    ("POST", "/api/services/"): ("service.created",),
    ("PUT", "/api/services/{service_id}"): ("service.edited",),
    ("DELETE", "/api/services/{service_id}"): ("service.deleted",),
    ("POST", "/api/payments/"): ("payment.created", "payment.paid"),
    ("POST", "/api/payments/with-order"): (
        "payment.created",
        "payment.paid",
        "order.created",
        "order.paid",
    ),
    ("PUT", "/api/payments/{payment_id}"): (
        "payment.edited",
        "payment.paid",
        "payment.canceled",
        "topup.approved",
        "topup.rejected",
    ),
    ("PATCH", "/api/payments/{payment_id}/verify"): (
        "payment.verified",
        "payment.unverified",
    ),
    ("POST", "/api/payments/{payment_id}/reverse"): ("payment.reversed",),
    ("POST", "/api/transactions/"): ("balance.adjusted", "balance.bonus"),
    ("POST", "/api/notifications/bulk_send"): ("notification.created",),
    ("POST", "/api/notifications/"): ("notification.created",),
    ("PUT", "/api/notifications/{notification_id}"): ("notification.edited",),
    ("DELETE", "/api/notifications/{notification_id}"): ("notification.deleted",),
    ("POST", "/api/monitoring-results/"): "measurements a machine sends",
    ("POST", "/api/club/profile"): "only reads",
    ("POST", "/api/settings"): ("settings.edited",),
    ("PUT", "/api/settings/{key}"): ("settings.edited",),
    ("DELETE", "/api/settings/{key}"): ("settings.edited",),
    ("POST", "/api/settings/bulk"): ("settings.edited",),
    ("PUT", "/api/referral/settings"): ("settings.edited",),
    ("PUT", "/api/activity/settings"): ("settings.edited",),
    ("POST", "/api/payment-accounts/"): ("payment_account.created",),
    ("PUT", "/api/payment-accounts/{account_id}"): ("payment_account.edited",),
    ("DELETE", "/api/payment-accounts/{account_id}"): ("payment_account.deleted",),
    ("POST", "/api/middleware/hosts/{host_id}/test-connection"): "changes nothing",
    (
        "POST",
        "/api/middleware/hosts/{host_id}/refresh",
    ): "copies state from the servers",
    ("POST", "/api/middleware/hosts/test-connection"): "changes nothing",
    ("POST", "/api/middleware/inbounds/{inbound_id}/delete-all-clients"): (
        "inbound.clients_deleted",
    ),
    ("POST", "/api/middleware/hosts/{host_id}/turn-off-accounts"): (
        "host.accounts_off_asked",
        "inbound.accounts_off",
    ),
    ("POST", "/api/middleware/hosts/{host_id}/stop-turning-off"): (
        "host.accounts_off_stopped",
    ),
    ("POST", "/api/middleware/inbounds/{inbound_id}/turn-off-accounts"): (
        "inbound.accounts_off_asked",
        "inbound.accounts_off",
    ),
    ("POST", "/api/campaigns/preview_count"): "changes nothing",
    ("POST", "/api/campaigns/test_send"): "a test message to the admin",
    ("POST", "/api/campaigns/"): ("campaign.created",),
    ("POST", "/api/campaigns/invite"): ("campaign.created",),
    ("POST", "/api/campaigns/{campaign_id}/cancel"): ("campaign.canceled",),
    ("POST", "/api/discounts/"): ("discount.created",),
    ("PUT", "/api/discounts/{offer_id}"): ("discount.edited",),
    ("DELETE", "/api/discounts/{offer_id}"): ("discount.deleted",),
    ("POST", "/api/discounts/{offer_id}/pause"): ("discount.paused",),
    ("POST", "/api/discounts/{offer_id}/resume"): ("discount.resumed",),
    ("PUT", "/api/auto-messages/{kind}"): ("auto_message.edited",),
    ("POST", "/api/auto-messages/{kind}/test"): "a test message to the admin",
    ("POST", "/api/restart"): ("system.restarted",),
}

JOBS = {
    "process_paid_orders": (
        "order.completed",
        "account.created",
        "account.extended",
        "order.failed",
        "order.waiting_capacity",
    ),
    "run_review_account_jobs": (
        "account.expired",
        "account.disabled",
        "account.enabled",
    ),
    "run_remove_disabled_accounts_jobs": ("account.deleted",),
    "turn_off_accounts": ("inbound.accounts_off",),
    "run_campaigns": ("balance.reward",),
    "clean_activity_log": ("log.cleaned",),
    "check_ledger": ("ledger.mismatch",),
    "run_stale_topup_reminder": ("topup.waiting",),
    "sync_new_accounts": "copies state to the servers",
    "sync_accounts_traffic": "copies state from the servers",
    "process_pending_notifications": "messages are listed under Notifications",
    "used_traffic_notification_job": "messages are listed under Notifications",
    "expire_time_notification_job": "messages are listed under Notifications",
    "run_auto_messages": "messages are listed under Notifications",
    "run_topup_sweeper": "drops conversations nobody finished",
}


def _python_files(folder):
    return glob.glob(os.path.join("src", folder, "**", "*.py"), recursive=True)


def _calls(files, *names):
    """Every call of one of these functions in the source."""
    for path in files:
        with open(path, encoding="utf-8") as source:
            tree = ast.parse(source.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", getattr(node.func, "attr", None))
                if name in names:
                    yield node


class CompletenessTest(unittest.TestCase):
    def test_every_route_that_changes_data_is_listed(self):
        with patch.dict(os.environ, {"ELORA_CHECK_MODE": "1"}):
            from src import app

        found = {
            (method, route.path)
            for route in app.routes
            for method in getattr(route, "methods", None) or ()
            if method in ("POST", "PUT", "PATCH", "DELETE")
        }
        self.assertEqual(found - set(ROUTES), set(), "new: decide what it records")
        self.assertEqual(set(ROUTES) - found, set(), "no longer exists")

    def test_every_job_is_listed(self):
        found = set()
        for call in _calls(_python_files("."), "add_job"):
            func = [k.value for k in call.keywords if k.arg == "func"]
            self.assertTrue(func, "pass the job as func=")
            found.add(func[0].id)
        self.assertEqual(found, set(JOBS))

    def test_the_lists_name_known_actions(self):
        for value in (*ROUTES.values(), *JOBS.values()):
            if isinstance(value, tuple):
                self.assertLessEqual(set(value), KNOWN)

    def test_only_known_actions_are_recorded(self):
        for call in _calls(_python_files("."), "record", "record_now"):
            for argument in call.args[:2]:
                for node in ast.walk(argument):
                    if isinstance(node, ast.Constant) and "." in str(node.value):
                        self.assertIn(node.value, KNOWN)

    def test_every_known_action_is_used(self):
        used = set()
        for path in _python_files("."):
            if path.endswith(os.path.join("activity", "actions.py")):
                continue
            with open(path, encoding="utf-8") as source:
                for node in ast.walk(ast.parse(source.read())):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str):
                        used.add(node.value)
        self.assertEqual(KNOWN - used, set())


if __name__ == "__main__":
    unittest.main()
