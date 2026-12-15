import string
from datetime import datetime, timedelta, timezone
from unittest import mock

from pydantic import ValidationError
from sqlalchemy import event

from src.campaign.models import Campaign
from src.campaign.schemas import CampaignSegment
from src.discount import service
from src.discount.exc import (
    DiscountChangeNotAllowed,
    DiscountCodeTaken,
    DiscountRefused,
)
from src.discount.models import (
    DiscountCode,
    DiscountOffer,
    DiscountOfferService,
    DiscountSavedCode,
)
from src.discount.rules import check_customer
from src.discount.schemas import (
    CODE_PATTERN,
    OfferCreate,
    OfferKind,
    OfferStatus,
    OfferUpdate,
    normalize_code,
)
from src.discount.schemas import DiscountReason as R
from tests.discount_db import NOW, DiscountTestCase

DAY = timedelta(days=1)


def body(**fields):
    values = dict(
        name="Nowruz",
        kind="shared",
        discount_type="percent",
        discount_value=20,
        code="nowruz20",
    )
    values.update(fields)
    return values


class TestSchemas(DiscountTestCase):
    def test_normalize_code(self):
        self.assertEqual(normalize_code(" nowruz۲۰ "), "NOWRUZ20")
        self.assertEqual(normalize_code("ab\u0661\u0662cd"), "AB12CD")
        self.assertRegex("A_B-9", CODE_PATTERN)

    def test_a_good_shared_offer(self):
        data = OfferCreate(**body())
        self.assertEqual(data.code, "NOWRUZ20")
        self.assertEqual(data.max_uses_per_user, 1)

    def test_percent_bounds(self):
        for value in (0, 101, -5):
            with self.assertRaises(ValidationError):
                OfferCreate(**body(discount_value=value))
        OfferCreate(**body(discount_value=100))
        OfferCreate(**body(discount_value=1))

    def test_fixed_needs_a_value_and_no_cap(self):
        with self.assertRaises(ValidationError):
            OfferCreate(**body(discount_type="fixed", discount_value=0))
        with self.assertRaises(ValidationError):
            OfferCreate(
                **body(discount_type="fixed", discount_value=5000, max_discount=100)
            )
        OfferCreate(**body(discount_type="fixed", discount_value=5000))

    def test_negative_numbers_and_inverted_ranges_are_refused(self):
        for field in ("min_balance", "max_order_amount", "min_purchases", "max_uses"):
            with self.assertRaises(ValidationError, msg=field):
                OfferCreate(**body(**{field: -1}))
        for low, high in (
            ("min_order_amount", "max_order_amount"),
            ("min_total_spent", "max_total_spent"),
            ("min_purchases", "max_purchases"),
            ("min_balance", "max_balance"),
            ("min_member_days", "max_member_days"),
        ):
            with self.assertRaises(ValidationError, msg=low):
                OfferCreate(**body(**{low: 10, high: 9}))
            OfferCreate(**body(**{low: 10, high: 10}))

    def test_end_must_be_after_start(self):
        with self.assertRaises(ValidationError):
            OfferCreate(**body(starts_at=NOW, ends_at=NOW))
        OfferCreate(**body(starts_at=NOW, ends_at=NOW + DAY))

    def test_zoned_times_become_naive_utc(self):
        tehran = timezone(timedelta(hours=3, minutes=30))
        data = OfferCreate(**body(ends_at=datetime(2026, 12, 20, 12, 0, tzinfo=tehran)))
        self.assertEqual(data.ends_at, datetime(2026, 12, 20, 8, 30))
        self.assertIsNone(data.ends_at.tzinfo)

    def test_kind_rules(self):
        with self.assertRaises(ValidationError):  # shared needs a code
            OfferCreate(**body(code=None))
        with self.assertRaises(ValidationError):  # shared has no valid_days
            OfferCreate(**body(valid_days=7))
        with self.assertRaises(ValidationError):  # personal has no code
            OfferCreate(**body(kind="personal"))
        personal = OfferCreate(**body(kind="personal", code=None, max_uses_per_user=5))
        self.assertEqual(personal.max_uses_per_user, 1)
        OfferCreate(**body(kind="personal", code=None, valid_days=7))

    def test_a_bad_code_is_refused(self):
        for code in ("abc", "x" * 33, "bad code", "عالی!!"):
            with self.assertRaises(ValidationError, msg=code):
                OfferCreate(**body(code=code))

    def test_services_are_needed_when_not_all(self):
        with self.assertRaises(ValidationError):
            OfferCreate(**body(all_services=False, service_ids=[]))
        OfferCreate(**body(all_services=False, service_ids=[1]))

    def test_channel_forms(self):
        for given in (
            "mychannel",
            "@mychannel",
            "t.me/mychannel",
            "https://t.me/mychannel",
        ):
            self.assertEqual(OfferCreate(**body(channel=given)).channel, "mychannel")
        self.assertIsNone(OfferCreate(**body(channel="  ")).channel)
        for bad in ("t.me/+AbCdEfGh1234", "ab", "1abcdef", "bad name", "@a-b-c-d-e"):
            with self.assertRaises(ValidationError, msg=bad):
                OfferCreate(**body(channel=bad))


class TestSavedCodes(DiscountTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user()

    def test_a_code_is_found_whatever_the_spelling(self):
        offer = self.make_offer()
        code = self.make_code(offer, "NOWRUZ20")
        found, found_offer = service.find_code(self.db, " nowruz۲۰ ", self.user.id)
        self.assertEqual((found.id, found_offer.id), (code.id, offer.id))

    def test_unknown_and_malformed_codes_are_not_found(self):
        for text in ("NOPE1234", "", "ab", "x" * 40):
            with self.assertRaises(DiscountRefused) as caught:
                service.find_code(self.db, text, self.user.id)
            self.assertEqual(caught.exception.reason, R.not_found)

    def test_a_strangers_personal_code_looks_like_it_does_not_exist(self):
        other = self.make_user()
        offer = self.make_offer(kind=OfferKind.personal)
        self.make_code(offer, "ZZZZ9999", user=other)
        with self.assertRaises(DiscountRefused) as caught:
            service.save_code(self.db, self.user, "zzzz9999")
        self.assertEqual(caught.exception.reason, R.not_found)
        self.assertIsNone(service.saved_code(self.db, self.user.id))

    def test_save_replace_and_remove(self):
        first = self.make_code(self.make_offer(), "FIRST111")
        second = self.make_code(self.make_offer(), "SECOND22")
        service.save_code(self.db, self.user, "first111")
        self.assertEqual(service.saved_code(self.db, self.user.id)[0].id, first.id)
        service.save_code(self.db, self.user, "second22")
        self.assertEqual(service.saved_code(self.db, self.user.id)[0].id, second.id)
        self.assertEqual(self.db.query(DiscountSavedCode).count(), 1)
        service.remove_saved_code(self.db, self.user.id)
        self.assertIsNone(service.saved_code(self.db, self.user.id))
        service.remove_saved_code(self.db, self.user.id)  # nothing to remove

    def test_a_refused_code_leaves_the_earlier_one(self):
        good = self.make_code(self.make_offer(), "GOOD1111")
        self.make_code(self.make_offer(active=False), "PAUSED22")
        service.save_code(self.db, self.user, "good1111")
        with self.assertRaises(DiscountRefused) as caught:
            service.save_code(self.db, self.user, "paused22")
        self.assertEqual(caught.exception.reason, R.paused)
        self.assertEqual(service.saved_code(self.db, self.user.id)[0].id, good.id)

    def test_saving_does_not_check_balance_or_channel(self):
        self.make_code(
            self.make_offer(min_balance=10**9, channel="mychannel"), "RICH1111"
        )
        service.save_code(self.db, self.user, "rich1111")

    def test_saving_twice_keeps_one_row(self):
        self.make_code(self.make_offer(), "TWICE111")
        service.save_code(self.db, self.user, "twice111")
        service.save_code(self.db, self.user, "twice111")
        self.assertEqual(self.db.query(DiscountSavedCode).count(), 1)

    def test_two_messages_at_once_do_not_raise(self):
        first = self.make_code(self.make_offer(), "FIRST111")
        second = self.make_code(self.make_offer(), "SECOND22")
        service.save_code(self.db, self.user, "first111")
        # the other message inserted its row after we looked: db.get misses it
        real_get = self.db.get
        blind = lambda model, key: (
            None if model is DiscountSavedCode else real_get(model, key)
        )
        with mock.patch.object(self.db, "get", side_effect=blind):
            service.save_code(self.db, self.user, "second22")
        self.assertEqual(self.db.query(DiscountSavedCode).count(), 1)
        self.assertEqual(service.saved_code(self.db, self.user.id)[0].id, second.id)
        self.assertNotEqual(first.id, second.id)


class TestIssueCodes(DiscountTestCase):
    def setUp(self):
        super().setUp()
        self.users = [self.make_user() for _ in range(3)]
        self.offer = self.make_offer(kind=OfferKind.personal)
        self.campaign = Campaign(
            name="c",
            segment=CampaignSegment.all,
            message="m",
            total_recipients=3,
            created_by="a",
        )
        self.db.add(self.campaign)
        self.db.flush()

    def test_each_customer_gets_their_own_code(self):
        issued = service.issue_codes(
            self.db, self.offer, [u.id for u in self.users], self.campaign.id
        )
        self.assertEqual(set(issued), {u.id for u in self.users})
        self.assertEqual(len(set(issued.values())), 3)
        alphabet = set("ABCDEFGHJKMNPQRSTUVWXYZ23456789")
        for text in issued.values():
            self.assertEqual(len(text), 8)
            self.assertTrue(set(text) <= alphabet)
        rows = self.db.query(DiscountCode).all()
        self.assertEqual({r.user_id: r.code for r in rows}, issued)
        self.assertTrue(all(r.campaign_id == self.campaign.id for r in rows))

    def test_it_never_commits(self):
        service.issue_codes(self.db, self.offer, [self.users[0].id], self.campaign.id)
        self.db.rollback()
        self.assertEqual(self.db.query(DiscountCode).count(), 0)

    def test_a_text_that_exists_is_replaced(self):
        self.make_code(self.offer, "AAAAAAAA", user=self.users[0])
        with mock.patch.object(
            service, "_random_code", side_effect=["AAAAAAAA", "AAAAAAAA", "BBBBBBBB"]
        ):
            issued = service.issue_codes(
                self.db, self.offer, [self.users[1].id], self.campaign.id
            )
        self.assertEqual(issued, {self.users[1].id: "BBBBBBBB"})

    def test_a_code_lives_valid_days_from_now(self):
        offer = self.make_offer(kind=OfferKind.personal, valid_days=10)
        service.issue_codes(self.db, offer, [self.users[0].id], self.campaign.id)
        row = self.db.query(DiscountCode).filter_by(offer_id=offer.id).one()
        self.assertAlmostEqual(
            row.expires_at, datetime.utcnow() + 10 * DAY, delta=timedelta(minutes=1)
        )

    def test_extending_the_offer_keeps_codes_already_sent_working(self):
        old_end = datetime.utcnow() + 2 * DAY
        offer = self.make_offer(kind=OfferKind.personal, valid_days=10, ends_at=old_end)
        service.issue_codes(self.db, offer, [self.users[0].id], self.campaign.id)
        code = self.db.query(DiscountCode).filter_by(offer_id=offer.id).one()
        self.assertGreater(code.expires_at, old_end + 5 * DAY)  # not cut to the end
        offer.ends_at = old_end + 20 * DAY  # admin extends the offer
        after_old_end = old_end + 3 * DAY
        check_customer(self.db, offer, code, self.users[0], after_old_end)
        with self.assertRaises(DiscountRefused) as caught:
            check_customer(self.db, offer, code, self.users[0], code.expires_at + DAY)
        self.assertEqual(caught.exception.reason, R.ended)

    def test_a_clash_inside_the_batch_is_replaced(self):
        with mock.patch.object(
            service, "_random_code", side_effect=["CCCCCCCC", "CCCCCCCC", "DDDDDDDD"]
        ):
            issued = service.issue_codes(
                self.db,
                self.offer,
                [self.users[0].id, self.users[1].id],
                self.campaign.id,
            )
        self.assertEqual(
            issued, {self.users[0].id: "CCCCCCCC", self.users[1].id: "DDDDDDDD"}
        )

    def test_selects_do_not_grow_with_the_recipients(self):
        def selects(count):
            seen = []

            def spy(conn, cursor, statement, *rest):
                if statement.lstrip().upper().startswith("SELECT"):
                    seen.append(statement)

            event.listen(self.engine, "before_cursor_execute", spy)
            try:
                service.issue_codes(
                    self.db,
                    self.offer,
                    list(range(1000, 1000 + count)),
                    self.campaign.id,
                )
            finally:
                event.remove(self.engine, "before_cursor_execute", spy)
            return len(seen)

        self.assertEqual(selects(5), selects(1200) - 2)  # 1200 = 3 chunks of 500
        self.assertEqual(self.db.query(DiscountCode).count(), 1205)

    def test_a_shared_offer_cannot_issue(self):
        shared = self.make_offer()
        with self.assertRaises(ValueError):
            service.issue_codes(self.db, shared, [self.users[0].id], self.campaign.id)


class TestOffers(DiscountTestCase):
    def test_create_shared_offer_with_services(self):
        s1, s2 = self.make_service(), self.make_service()
        offer = service.create_offer(
            self.db,
            OfferCreate(**body(all_services=False, service_ids=[s1.id, s2.id])),
            "admin",
        )
        self.assertEqual(offer.created_by, "admin")
        self.assertEqual(offer.used_count, 0)
        self.assertIs(offer.all_services, False)
        self.assertEqual(
            {r.service_id for r in self.db.query(DiscountOfferService)}, {s1.id, s2.id}
        )
        self.assertEqual(self.db.query(DiscountCode).one().code, "NOWRUZ20")

    def test_duplicate_code_text_is_taken(self):
        service.create_offer(self.db, OfferCreate(**body()), "admin")
        with self.assertRaises(DiscountCodeTaken):
            service.create_offer(self.db, OfferCreate(**body(name="Other")), "admin")
        self.assertEqual(self.db.query(DiscountOffer).count(), 1)

    def test_unknown_service_is_refused(self):
        with self.assertRaises(DiscountChangeNotAllowed):
            service.create_offer(
                self.db,
                OfferCreate(**body(all_services=False, service_ids=[999])),
                "admin",
            )
        self.assertEqual(self.db.query(DiscountOffer).count(), 0)

    def test_update_changes_everything_but_kind_and_code(self):
        s1 = self.make_service()
        offer = service.create_offer(self.db, OfferCreate(**body()), "admin")
        offer.used_count = 7
        self.db.commit()
        updated = service.update_offer(
            self.db,
            offer,
            OfferUpdate(
                **body(
                    name="New name",
                    discount_value=30,
                    all_services=False,
                    service_ids=[s1.id],
                    max_uses=100,
                    used_count=0,
                )
            ),
        )
        self.assertEqual((updated.name, updated.discount_value), ("New name", 30))
        self.assertEqual(updated.max_uses, 100)
        self.assertEqual(updated.used_count, 7)  # never taken from input
        self.assertEqual(
            [r.service_id for r in self.db.query(DiscountOfferService)], [s1.id]
        )

    def test_update_cannot_change_kind_or_code(self):
        offer = service.create_offer(self.db, OfferCreate(**body()), "admin")
        with self.assertRaises(DiscountChangeNotAllowed):
            service.update_offer(self.db, offer, OfferUpdate(**body(code="OTHER123")))
        with self.assertRaises(DiscountChangeNotAllowed):
            service.update_offer(
                self.db, offer, OfferUpdate(**body(kind="personal", code=None))
            )
        # the same code in a different spelling is the same code
        service.update_offer(self.db, offer, OfferUpdate(**body(code=" Nowruz20 ")))

    def test_pause_and_resume(self):
        offer = service.create_offer(self.db, OfferCreate(**body()), "admin")
        self.assertIs(service.set_active(self.db, offer, False).active, False)
        self.assertIs(service.set_active(self.db, offer, True).active, True)

    def test_delete_a_new_offer_with_its_codes(self):
        offer = service.create_offer(self.db, OfferCreate(**body()), "admin")
        service.delete_offer(self.db, offer)
        self.assertEqual(self.db.query(DiscountOffer).count(), 0)
        self.assertEqual(self.db.query(DiscountCode).count(), 0)

    def test_an_offer_with_a_use_cannot_be_deleted(self):
        user = self.make_user()
        offer = service.create_offer(self.db, OfferCreate(**body()), "admin")
        code = self.db.query(DiscountCode).one()
        self.make_use(offer, code, user)
        self.db.commit()
        with self.assertRaises(DiscountChangeNotAllowed):
            service.delete_offer(self.db, offer)
        self.assertEqual(self.db.query(DiscountOffer).count(), 1)

    def test_an_offer_used_in_a_campaign_cannot_be_deleted(self):
        offer = service.create_offer(self.db, OfferCreate(**body()), "admin")
        self.db.add(
            Campaign(
                name="c",
                segment=CampaignSegment.all,
                message="m",
                total_recipients=1,
                created_by="a",
                discount_offer_id=offer.id,
            )
        )
        self.db.commit()
        with self.assertRaises(DiscountChangeNotAllowed):
            service.delete_offer(self.db, offer)
        self.assertEqual(self.db.query(DiscountOffer).count(), 1)

    def test_a_database_refusal_is_a_change_not_allowed(self):
        offer = service.create_offer(self.db, OfferCreate(**body()), "admin")
        from sqlalchemy.exc import IntegrityError

        with mock.patch.object(
            self.db, "commit", side_effect=IntegrityError("x", {}, Exception())
        ):
            with self.assertRaises(DiscountChangeNotAllowed):
                service.delete_offer(self.db, offer)

    def test_offer_status(self):
        def status(**fields):
            return service.offer_status(self.make_offer(**fields), NOW)

        self.assertEqual(status(), OfferStatus.active)
        self.assertEqual(status(starts_at=NOW + DAY), OfferStatus.scheduled)
        self.assertEqual(status(ends_at=NOW), OfferStatus.ended)
        self.assertEqual(status(max_uses=3, used_count=3), OfferStatus.used_up)
        self.assertEqual(status(active=False), OfferStatus.paused)
        # priority: paused > ended > used_up > scheduled > active
        self.assertEqual(
            status(active=False, ends_at=NOW - DAY, max_uses=1, used_count=1),
            OfferStatus.paused,
        )
        self.assertEqual(
            status(ends_at=NOW - DAY, max_uses=1, used_count=1), OfferStatus.ended
        )
        self.assertEqual(
            status(starts_at=NOW + DAY, max_uses=1, used_count=1), OfferStatus.used_up
        )
