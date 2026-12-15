"""Discount admin API. Endpoint functions are called directly (no httpx here)."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from fastapi.routing import APIRoute
from pydantic import ValidationError
from sqlalchemy import event, text

import src.discount.router as router
import src.discount.service as service
from src import app
from src.admins.schemas import Admin
from src.campaign.models import Campaign
from src.campaign.schemas import CampaignSegment
from src.commerce.models import Service
from src.discount.models import DiscountOffer, DiscountOfferService
from src.discount.schemas import DiscountType, OfferCreate, OfferKind, OfferStatus
from src.notification.models import Notification
from src.notification.schemas import NotificationStatus, NotificationType
from tests.discount_db import NOW, DiscountTestCase

ADMIN = Admin(username="boss")


def body(**fields):
    values = dict(
        name="Nowruz",
        kind="shared",
        discount_type="percent",
        discount_value=20,
        code="NOWRUZ20",
    )
    values.update(fields)
    return OfferCreate(**values)


def error_of(call, *args, **kwargs):
    try:
        call(*args, **kwargs)
    except HTTPException as error:
        return error
    raise AssertionError("no HTTPException")


class TestDiscountRouter(DiscountTestCase):
    def create(self, **fields):
        return router.create(body(**fields), db=self.db, admin=ADMIN)

    # ---- access
    def test_routes_are_registered(self):
        paths = app.openapi()["paths"]
        for path in [
            "/api/discounts/",
            "/api/discounts/usable",
            "/api/discounts/{offer_id}",
            "/api/discounts/{offer_id}/pause",
            "/api/discounts/{offer_id}/resume",
            "/api/discounts/{offer_id}/results",
            "/api/discounts/{offer_id}/uses",
        ]:
            self.assertIn(path, paths)

    def test_every_route_needs_an_admin(self):
        def calls(dependant):
            for dep in dependant.dependencies:
                yield dep.call
                yield from calls(dep)

        routes = [r for r in router.discount_router.routes if isinstance(r, APIRoute)]
        self.assertGreaterEqual(len(routes), 9)
        for route in routes:
            with self.subTest(route=route.path, methods=route.methods):
                self.assertIn(Admin.get_current, list(calls(route.dependant)))

    # ---- create / update / delete
    def test_created_by_is_the_signed_in_admin(self):
        data = body()
        data = OfferCreate(**{**data.dict(), "created_by": "someone else"})
        row = router.create(data, db=self.db, admin=ADMIN)
        self.assertEqual(self.db.get(DiscountOffer, row["id"]).created_by, "boss")
        self.assertNotIn("created_by", OfferCreate.__fields__)

    def test_create_returns_the_row_with_code_and_status(self):
        row = self.create(starts_at=datetime.utcnow() + timedelta(days=1))
        self.assertEqual(row["code"], "NOWRUZ20")
        self.assertEqual(row["status"], OfferStatus.scheduled)
        self.assertEqual(row["uses"], 0)

    def test_validation_limits(self):
        for bad in (
            dict(discount_value=0),
            dict(discount_value=101),
            dict(max_uses=0),
            dict(min_balance=-1),
            dict(min_order_amount=500, max_order_amount=100),
            dict(starts_at=NOW, ends_at=NOW - timedelta(days=1)),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                body(**bad)

    def test_duplicate_code_is_409(self):
        self.create()
        self.assertEqual(error_of(self.create, name="Other").status_code, 409)

    def test_kind_and_code_cannot_change(self):
        row = self.create()
        for change in (dict(kind="personal", code=None), dict(code="OTHER99")):
            with self.subTest(change=change):
                error = error_of(
                    router.update,
                    row["id"],
                    OfferCreate(**{**body().dict(), **change}),
                    db=self.db,
                    admin=ADMIN,
                )
                self.assertEqual(error.status_code, 400)

    def test_update_changes_the_rest(self):
        row = self.create()
        out = router.update(
            row["id"], body(name="Renamed", discount_value=30), db=self.db, admin=ADMIN
        )
        self.assertEqual((out["name"], out["discount_value"]), ("Renamed", 30))

    def test_unknown_offer_is_404(self):
        for call in (
            lambda: router.get_offer(999, db=self.db, admin=ADMIN),
            lambda: router.update(999, body(), db=self.db, admin=ADMIN),
            lambda: router.delete(999, db=self.db, admin=ADMIN),
            lambda: router.pause(999, db=self.db, admin=ADMIN),
            lambda: router.resume(999, db=self.db, admin=ADMIN),
            lambda: router.results(999, db=self.db, admin=ADMIN),
            lambda: router.uses(999, offset=0, limit=20, db=self.db, admin=ADMIN),
        ):
            self.assertEqual(error_of(call).status_code, 404)

    def test_pause_resume_and_delete(self):
        row = self.create()
        self.assertEqual(
            router.pause(row["id"], db=self.db, admin=ADMIN)["status"],
            OfferStatus.paused,
        )
        self.assertEqual(
            router.resume(row["id"], db=self.db, admin=ADMIN)["status"],
            OfferStatus.active,
        )
        router.delete(row["id"], db=self.db, admin=ADMIN)
        self.assertEqual(
            error_of(router.get_offer, row["id"], db=self.db, admin=ADMIN).status_code,
            404,
        )

    def test_an_offer_with_uses_cannot_be_deleted(self):
        offer = self.make_offer()
        code = self.make_code(offer)
        self.make_use(offer, code, self.make_user())
        self.db.commit()
        self.assertEqual(
            error_of(router.delete, offer.id, db=self.db, admin=ADMIN).status_code, 400
        )

    # ---- a service deleted at the same moment
    def foreign_keys_on(self):
        self.db.commit()
        self.db.execute(text("PRAGMA foreign_keys=ON"))

    def test_create_with_a_vanished_service_says_so_not_code_taken(self):
        self.foreign_keys_on()
        with patch.object(service, "_check_services"):
            error = error_of(
                self.create, all_services=False, service_ids=[999], code="FRESH99"
            )
        self.assertEqual(error.status_code, 400)
        self.assertIn("no longer exists", error.detail)

    def test_update_with_a_vanished_service_says_so(self):
        row = self.create()
        self.foreign_keys_on()
        with patch.object(service, "_check_services"):
            error = error_of(
                router.update,
                row["id"],
                body(all_services=False, service_ids=[999]),
                db=self.db,
                admin=ADMIN,
            )
        self.assertEqual(error.status_code, 400)
        self.assertIn("no longer exists", error.detail)

    def test_unknown_service_is_400(self):
        error = error_of(self.create, all_services=False, service_ids=[999])
        self.assertEqual(error.status_code, 400)

    # ---- channel
    def bot(self, member_status=None, error=None):
        bot = MagicMock()
        bot.get_me.return_value = MagicMock(id=7)
        if error:
            bot.get_chat_member.side_effect = error
        else:
            bot.get_chat_member.return_value = MagicMock(status=member_status)
        return bot

    def test_channel_needs_the_bot_as_admin(self):
        with patch("src.telegram.bot", self.bot("member")):
            error = error_of(self.create, channel="@mychannel")
        self.assertEqual(error.status_code, 400)
        self.assertIn("Add the bot as an admin of @mychannel first", error.detail)
        self.assertEqual(self.db.query(DiscountOffer).count(), 0)

    def test_channel_accepted_for_an_admin_bot(self):
        with patch("src.telegram.bot", self.bot("administrator")):
            row = self.create(channel="@mychannel")
        self.assertEqual(row["channel"], "mychannel")

    def test_channel_telegram_network_failure(self):
        with patch("src.telegram.bot", self.bot(error=ConnectionError("down"))):
            error = error_of(self.create, channel="mychannel")
        self.assertEqual(error.detail, "Could not reach Telegram, try again")

    def test_unchanged_channel_is_not_asked_again(self):
        with patch("src.telegram.bot", self.bot("creator")):
            row = self.create(channel="mychannel")
        silent = self.bot(error=ConnectionError("down"))
        with patch("src.telegram.bot", silent):
            router.update(
                row["id"], body(channel="mychannel", name="x"), db=self.db, admin=ADMIN
            )
        silent.get_chat_member.assert_not_called()
        with patch("src.telegram.bot", silent):
            error = error_of(
                router.update,
                row["id"],
                body(channel="another1"),
                db=self.db,
                admin=ADMIN,
            )
        self.assertEqual(error.status_code, 400)

    # ---- list and totals
    def test_totals_after_two_uses(self):
        row = self.create()
        offer = self.db.get(DiscountOffer, row["id"])
        from src.discount.models import DiscountCode

        code = self.db.query(DiscountCode).filter_by(offer_id=offer.id).one()
        self.make_use(offer, code, self.make_user(), paid=400_000)
        self.make_use(offer, code, self.make_user(), paid=450_000)
        self.db.commit()
        out = router.list_all(offset=0, limit=20, q=None, db=self.db, admin=ADMIN)
        self.assertEqual(out["total"], 1)
        item = out["discounts"][0]
        self.assertEqual(
            (item["uses"], item["sales"], item["cost"]),
            (2, 850_000, 100_000 + 50_000),
        )
        self.assertEqual(item["code"], "NOWRUZ20")

    def selects_for_listing(self, offers):
        for i in range(offers):
            self.create(name=f"o{i}", code=f"CODE{self._seq}{i}A")
            self._seq += 1
        counter = []

        def count(conn, cursor, statement, *args):
            counter.append(statement)

        event.listen(self.engine, "before_cursor_execute", count)
        try:
            router.list_all(offset=0, limit=20, q=None, db=self.db, admin=ADMIN)
        finally:
            event.remove(self.engine, "before_cursor_execute", count)
        return len(counter)

    def test_list_does_not_query_per_offer(self):
        few = self.selects_for_listing(1)
        self.tearDown()
        self.setUp()
        many = self.selects_for_listing(6)
        self.assertEqual(few, many)

    def listed(self, q):
        out = router.list_all(offset=0, limit=20, q=q, db=self.db, admin=ADMIN)
        return [d["name"] for d in out["discounts"]], out["total"]

    def test_search_finds_an_offer_by_name_or_any_of_its_codes(self):
        shared = self.make_offer(name="Nowruz")
        self.make_code(shared, text="SPRING_20")
        personal = self.make_offer(name="Come back", kind=OfferKind.personal)
        for _ in range(3):
            self.make_code(personal, user=self.make_user())
        quoted = self.make_code(personal, text="ZZ9QX", user=self.make_user())
        self.db.commit()
        self.assertEqual(self.listed("nowr"), (["Nowruz"], 1))
        self.assertEqual(self.listed("spring_20"), (["Nowruz"], 1))
        # a customer quotes a personal code
        self.assertEqual(self.listed(quoted.code.lower()), (["Come back"], 1))
        # many codes match, the offer is listed once and counted once
        self.assertEqual(self.listed("CODE"), (["Come back"], 1))
        self.assertEqual(self.listed("nothing"), ([], 0))
        self.assertEqual(self.listed(None)[1], 2)
        self.assertEqual(self.listed("  ")[1], 2)

    def test_search_treats_percent_and_underscore_as_plain_text(self):
        self.make_offer(name="A_B")
        self.make_offer(name="AxB")
        self.make_offer(name="100% sure")
        self.db.commit()
        self.assertEqual(self.listed("a_b"), (["A_B"], 1))
        self.assertEqual(self.listed("%"), (["100% sure"], 1))
        self.assertEqual(self.listed("_"), (["A_B"], 1))

    def test_a_deleted_order_and_customer_still_count(self):
        offer = self.make_offer()
        code = self.make_code(offer)
        user = self.make_user()
        order = self.make_order(user)
        self.make_use(offer, code, user, order=order, paid=300_000)
        self.db.commit()
        from src.discount.models import DiscountUse

        use = self.db.query(DiscountUse).one()
        use.order_id = None
        use.user_id = None
        self.db.commit()
        item = router.list_all(offset=0, limit=20, q=None, db=self.db, admin=ADMIN)[
            "discounts"
        ][0]
        self.assertEqual((item["uses"], item["sales"]), (1, 300_000))
        page = router.uses(offer.id, offset=0, limit=20, db=self.db, admin=ADMIN)
        self.assertEqual(page["total"], 1)
        self.assertIsNone(page["uses"][0]["customer"])
        self.assertIsNone(page["uses"][0]["order_id"])
        self.assertEqual(page["uses"][0]["paid"], 300_000)
        results = router.results(offer.id, db=self.db, admin=ADMIN)
        self.assertEqual(
            (results["uses"], results["customers"], results["paid"]), (1, 0, 300_000)
        )

    def test_usable_lists_only_active_and_scheduled(self):
        now = datetime.utcnow()
        active = self.make_offer(name="a")
        scheduled = self.make_offer(name="s", starts_at=now + timedelta(days=2))
        self.make_offer(name="ended", ends_at=now - timedelta(days=1))
        self.make_offer(name="paused", active=False)
        self.make_offer(name="full", max_uses=1, used_count=1)
        self.db.commit()
        out = router.usable(db=self.db, admin=ADMIN)["discounts"]
        self.assertEqual({r["id"] for r in out}, {active.id, scheduled.id})

    # ---- results
    def test_results_figures(self):
        offer = self.make_offer()
        code = self.make_code(offer)
        a, b = self.make_user(), self.make_user()
        self.make_use(offer, code, a, paid=400_000)
        self.make_use(offer, code, a, paid=400_000)
        self.make_use(offer, code, b, paid=400_000)
        self.db.commit()
        from src.discount.models import DiscountUse

        uses = self.db.query(DiscountUse).order_by(DiscountUse.id).all()
        uses[0].first_purchase = True
        self.db.commit()
        out = router.results(offer.id, db=self.db, admin=ADMIN)
        self.assertEqual(
            out,
            {
                "uses": 3,
                "customers": 2,
                "first_time_buyers": 1,
                "gross": 1_500_000,
                "code_discount": 300_000,
                "paid": 1_200_000,
                "codes_sent": None,
                "codes_used_percent": None,
            },
        )

    def test_codes_sent_counts_only_sent_messages(self):
        offer = self.make_offer(kind=OfferKind.personal)
        campaign = Campaign(
            name="c",
            segment=CampaignSegment.all,
            message="m",
            total_recipients=3,
            created_by="x",
        )
        self.db.add(campaign)
        self.db.flush()
        users = [self.make_user() for _ in range(3)]
        codes = [
            self.make_code(offer, f"PERS{i}AAA", user=u, campaign_id=campaign.id)
            for i, u in enumerate(users)
        ]
        for user, status in zip(
            users,
            (
                NotificationStatus.sent,
                NotificationStatus.sent,
                NotificationStatus.pending,
            ),
        ):
            self.db.add(
                Notification(
                    user_id=user.id,
                    campaign_id=campaign.id,
                    level=1,
                    message="m",
                    type=NotificationType.general,
                    status=status,
                )
            )
        self.make_use(offer, codes[0], users[0])
        self.db.commit()
        out = router.results(offer.id, db=self.db, admin=ADMIN)
        self.assertEqual(out["codes_sent"], 2)
        self.assertEqual(out["codes_used_percent"], 50.0)

    def test_uses_are_paged_newest_first(self):
        offer = self.make_offer()
        code = self.make_code(offer)
        user = self.make_user()
        for _ in range(3):
            self.make_use(offer, code, user)
        self.db.commit()
        page = router.uses(offer.id, offset=0, limit=2, db=self.db, admin=ADMIN)
        self.assertEqual(page["total"], 3)
        self.assertEqual(len(page["uses"]), 2)
        self.assertGreater(page["uses"][0]["id"], page["uses"][1]["id"])
