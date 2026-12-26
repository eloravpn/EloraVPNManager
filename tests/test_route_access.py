"""Who may call which route. A new route must be added to one of the three lists."""

import re
import unittest
from typing import get_args

from fastapi.routing import APIRoute
from pydantic import BaseModel

from src import app
from src.admins.schemas import Admin
from src.config_setting.models import ConfigSetting
from src.database import get_db
from src.hosts.schemas import HostResponse
from src.utils.jwt import create_admin_token
from tests.admin_db import call, make_admin, make_session

PUBLIC = {
    "GET /",
    "GET /api/health",
    "GET /api/sub/{uuid}",
    "GET /api/version",
    "GET /static/config.json",
    "POST /api/admin/token",
    "POST /api/club/profile",
}

ANY_ADMIN = {
    "POST /api/admin/me/telegram-link",
    "DELETE /api/admin/me/telegram-link",
    "GET /api/accounts/",
    "POST /api/accounts/",
    "PUT /api/accounts/bulk_extend",
    "GET /api/accounts/report",
    "GET /api/accounts/report_used_traffic",
    "GET /api/accounts/used_traffic",
    "DELETE /api/accounts/{account_id}",
    "GET /api/accounts/{account_id}",
    "PUT /api/accounts/{account_id}",
    "POST /api/accounts/{account_id}/reset_traffic",
    "GET /api/accounts/{account_id}/used_traffic",
    "GET /api/admin/me",
    "PUT /api/admin/me",
    "POST /api/admin/me/password",
    "POST /api/admin/me/sign-out-everywhere",
    "GET /api/auto-messages",
    "PUT /api/auto-messages/{kind}",
    "POST /api/auto-messages/{kind}/test",
    "GET /api/campaigns/",
    "POST /api/campaigns/",
    "POST /api/campaigns/invite",
    "GET /api/campaigns/invite/bot",
    "GET /api/campaigns/invite/text",
    "POST /api/campaigns/preview_count",
    "POST /api/campaigns/test_send",
    "GET /api/campaigns/{campaign_id}",
    "POST /api/campaigns/{campaign_id}/cancel",
    "GET /api/discounts/",
    "POST /api/discounts/",
    "GET /api/discounts/usable",
    "DELETE /api/discounts/{offer_id}",
    "GET /api/discounts/{offer_id}",
    "PUT /api/discounts/{offer_id}",
    "POST /api/discounts/{offer_id}/pause",
    "GET /api/discounts/{offer_id}/results",
    "POST /api/discounts/{offer_id}/resume",
    "GET /api/discounts/{offer_id}/uses",
    "GET /api/host-zones/",
    "POST /api/monitoring-results/",
    "GET /api/notifications/",
    "POST /api/notifications/",
    "POST /api/notifications/bulk_send",
    "DELETE /api/notifications/{notification_id}",
    "PUT /api/notifications/{notification_id}",
    "GET /api/orders/",
    "POST /api/orders/",
    "GET /api/orders/{order_id}",
    "PUT /api/orders/{order_id}",
    "POST /api/orders/{order_id}/cancel",
    "GET /api/orders/{order_id}/cancel-preview",
    "POST /api/orders/{order_id}/complete",
    "GET /api/orders/{order_id}/details",
    "POST /api/orders/{order_id}/pay",
    "GET /api/orders/{order_id}/pay-preview",
    "POST /api/orders/{order_id}/refund",
    "GET /api/orders/{order_id}/refund-preview",
    "GET /api/payment-accounts/",
    "GET /api/payment-accounts/{account_id}",
    "GET /api/payments/",
    "POST /api/payments/",
    "POST /api/payments/with-order",
    "GET /api/payments/{payment_id}",
    "PUT /api/payments/{payment_id}",
    "POST /api/payments/{payment_id}/reverse",
    "GET /api/payments/{payment_id}/reverse-preview",
    "PATCH /api/payments/{payment_id}/verify",
    "GET /api/reports/money",
    "GET /api/services/",
    "POST /api/services/",
    "DELETE /api/services/{service_id}",
    "GET /api/services/{service_id}",
    "PUT /api/services/{service_id}",
    "GET /api/transactions/",
    "POST /api/transactions/",
    "GET /api/transactions/{transaction_id}",
    "GET /api/users/",
    "POST /api/users/",
    "GET /api/users/lookup",
    "GET /api/users/segments",
    "DELETE /api/users/{user_id}",
    "GET /api/users/{user_id}",
    "PUT /api/users/{user_id}",
    "GET /api/users/{user_id}/statement",
}

OWNER = {
    "GET /api/activity",
    "GET /api/activity/actions",
    "GET /api/activity/settings",
    "PUT /api/activity/settings",
    "POST /api/admins/{admin_id}/telegram-link",
    "DELETE /api/admins/{admin_id}/telegram-link",
    "GET /api/admins/",
    "POST /api/admins/",
    "GET /api/admins/activity",
    "GET /api/admins/{admin_id}",
    "PUT /api/admins/{admin_id}",
    "POST /api/admins/{admin_id}/reset-password",
    "POST /api/host-zones/",
    "DELETE /api/host-zones/{host_zone_id}",
    "PUT /api/host-zones/{host_zone_id}",
    "GET /api/host-zones/{host_zone_id}/active-accounts",
    "GET /api/hosts/",
    "POST /api/hosts/",
    "DELETE /api/hosts/{host_id}",
    "GET /api/hosts/{host_id}",
    "PUT /api/hosts/{host_id}",
    "POST /api/inbound-links/",
    "GET /api/inbound-links/switch",
    "POST /api/inbound-links/switch",
    "DELETE /api/inbound-links/{link_id}",
    "PUT /api/inbound-links/{link_id}",
    "POST /api/inbound-links/{link_id}/copy",
    "GET /api/inbounds/",
    "DELETE /api/inbounds/{inbound_id}",
    "GET /api/inbounds/{inbound_id}",
    "PUT /api/inbounds/{inbound_id}",
    "POST /api/middleware/hosts/test-connection",
    "POST /api/middleware/hosts/{host_id}/refresh",
    "POST /api/middleware/hosts/{host_id}/stop-turning-off",
    "POST /api/middleware/hosts/{host_id}/test-connection",
    "POST /api/middleware/hosts/{host_id}/turn-off-accounts",
    "POST /api/middleware/inbounds/{inbound_id}/delete-all-clients",
    "POST /api/middleware/inbounds/{inbound_id}/turn-off-accounts",
    "POST /api/payment-accounts/",
    "DELETE /api/payment-accounts/{account_id}",
    "PUT /api/payment-accounts/{account_id}",
    "GET /api/referral/settings",
    "PUT /api/referral/settings",
    "POST /api/restart",
    "GET /api/settings",
    "POST /api/settings",
    "POST /api/settings/bulk",
    "DELETE /api/settings/{key}",
    "GET /api/settings/{key}",
    "PUT /api/settings/{key}",
}

# these two also open with a temporary password
TEMPORARY = {"GET /api/admin/me", "POST /api/admin/me/password"}


def dependency_calls(dependant):
    for dependency in dependant.dependencies:
        yield dependency.call
        yield from dependency_calls(dependency)


def kind(calls) -> str:
    if Admin.get_owner in calls:
        return "owner"
    if Admin.get_current in calls:
        return "admin"
    return "temporary" if Admin.get_signed_in in calls else "public"


def models(type_, seen=None) -> set:
    """Every model that can appear in an answer of this type."""
    seen = set() if seen is None else seen
    for argument in get_args(type_):
        models(argument, seen)
    if isinstance(type_, type) and issubclass(type_, BaseModel) and type_ not in seen:
        seen.add(type_)
        for field in type_.__fields__.values():
            models(field.outer_type_, seen)
    return seen


class RouteAccessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.routes = {
            f"{method} {route.path}": route
            for route in app.routes
            if isinstance(route, APIRoute)
            for method in route.methods
        }

    def setUp(self):
        self.db = make_session(ConfigSetting.__table__)
        self.addCleanup(self.db.close)
        app.dependency_overrides[get_db] = lambda: self.db
        self.addCleanup(app.dependency_overrides.clear)
        self.tokens = {
            role: create_admin_token(make_admin(self.db, role, role=role).id, 1)
            for role in ("owner", "admin")
        }

    def test_every_route_is_classified(self):
        self.assertEqual(set(self.routes), PUBLIC | ANY_ADMIN | OWNER)
        self.assertFalse(PUBLIC & ANY_ADMIN or PUBLIC & OWNER or ANY_ADMIN & OWNER)

    def test_routes_use_the_dependency_of_their_list(self):
        for name, route in self.routes.items():
            expected = "admin"
            for group, its_kind in (
                (PUBLIC, "public"),
                (OWNER, "owner"),
                (TEMPORARY, "temporary"),
            ):
                if name in group:
                    expected = its_kind
            with self.subTest(name):
                calls = list(dependency_calls(route.dependant))
                self.assertEqual(kind(calls), expected)

    def test_an_admin_is_refused_on_every_owner_route(self):
        for name in OWNER:
            method, path = name.split()
            path = re.sub(r"\{\w+\}", "1", path)
            with self.subTest(name):
                answer = call(method, path, token=self.tokens["admin"], body={})
                self.assertEqual(answer.status, 403)

    def test_server_logins_are_only_in_answers_for_owners(self):
        self.assertIn(
            HostResponse, models(self.routes["GET /api/inbounds/"].response_model)
        )
        for name in ANY_ADMIN | PUBLIC:
            with self.subTest(name):
                self.assertNotIn(HostResponse, models(self.routes[name].response_model))

    # --- the old setting for the admin's Telegram account

    def owner_call(self, method, path, body=None):
        return call(method, "/api" + path, token=self.tokens["owner"], body=body)

    def stored(self):
        return {row.key: row.value for row in self.db.query(ConfigSetting)}

    def test_telegram_admin_id_cannot_be_set(self):
        self.db.add(ConfigSetting(key="TELEGRAM_ADMIN_ID", value="5", value_type="int"))
        self.db.commit()
        one = {"key": "TELEGRAM_ADMIN_ID", "value": 7}
        many = {"settings": {"OTHER": "x", "TELEGRAM_ADMIN_ID": 7}}
        for method, path, body in (
            ("POST", "/settings", one),
            ("PUT", "/settings/OTHER", one),
            ("POST", "/settings/bulk", many),
            ("DELETE", "/settings/TELEGRAM_ADMIN_ID", None),
        ):
            with self.subTest(method + path):
                answer = self.owner_call(method, path, body)
                self.assertEqual(answer.status, 400)
                self.assertIn("My profile", answer.json()["detail"])
        self.assertEqual(self.stored(), {"TELEGRAM_ADMIN_ID": "5"})

    def test_telegram_admin_id_is_not_listed(self):
        for key in ("TELEGRAM_ADMIN_ID", "OTHER"):
            self.db.add(ConfigSetting(key=key, value="5", value_type="int"))
        self.db.commit()
        listed = self.owner_call("GET", "/settings").json()
        self.assertEqual([row["key"] for row in listed], ["OTHER"])

    def test_admins_can_read_the_invite_text_only(self):
        answer = call("GET", "/api/campaigns/invite/text", token=self.tokens["admin"])
        self.assertEqual(answer.status, 200)
        self.assertEqual(
            set(answer.json()), {"invite_message", "button_label", "share_text"}
        )


if __name__ == "__main__":
    unittest.main()
