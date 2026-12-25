"""Campaigns that carry a discount code."""

from datetime import timedelta
from unittest.mock import patch

from pydantic import ValidationError
from sqlalchemy import event

import src.campaign.service as campaign_service
from src.campaign.models import Campaign
from src.campaign.schemas import CampaignCreate, CampaignSegment
from src.campaign.service import (
    DiscountOfferUnusable,
    DuplicateCampaignError,
    create_campaign,
    send_test,
)
from src.discount.models import DiscountCode
from src.discount.schemas import OfferKind
from src.notification.models import Notification
from tests.discount_db import NOW, DiscountTestCase

PLACEHOLDER = "{discount_code}"
BUTTON = {"text": "Use it", "callback_data": "dc:use:{discount_code}"}


def data(**fields):
    values = dict(
        name="promo",
        segment=CampaignSegment.all,
        message="Hi {first_name}, your code: {discount_code}",
        keyboard=[[BUTTON]],
    )
    values.update(fields)
    return CampaignCreate(**values)


class TestCampaignDiscount(DiscountTestCase):
    def setUp(self):
        super().setUp()
        self.users = [self.make_user() for _ in range(3)]
        for user, name in zip(self.users, ["Ali", "Sara", "{discount_code}"]):
            user.first_name = name
        self.db.commit()

    def personal(self, **fields):
        return self.make_offer(kind=OfferKind.personal, name="Come back", **fields)

    def shared(self, text="NOW_RUZ-20", **fields):
        offer = self.make_offer(**fields)
        self.make_code(offer, text=text)
        self.db.commit()
        return offer

    def notes(self, campaign):
        return {
            n.user_id: n
            for n in self.db.query(Notification).filter_by(campaign_id=campaign.id)
        }

    # ---- personal codes reach the right person
    def test_each_recipient_gets_their_own_code_in_text_and_button(self):
        offer = self.personal()
        self.db.commit()
        campaign = create_campaign(self.db, data(discount_offer_id=offer.id), "admin")
        notes = self.notes(campaign)
        self.assertEqual(len(notes), 3)
        codes = {
            c.user_id: c.code
            for c in self.db.query(DiscountCode).filter_by(offer_id=offer.id)
        }
        self.assertEqual(len(set(codes.values())), 3)
        for user in self.users:
            note, code = notes[user.id], codes[user.id]
            self.assertIn(f"your code: {code}", note.message)
            self.assertEqual(
                note.keyboard, [[{"text": "Use it", "callback_data": f"dc:use:{code}"}]]
            )
            self.assertLessEqual(len(note.keyboard[0][0]["callback_data"].encode()), 64)
            row = self.db.query(DiscountCode).filter_by(user_id=user.id).one()
            self.assertEqual((row.code, row.campaign_id), (code, campaign.id))

    def test_a_customer_named_like_the_placeholder_changes_nothing(self):
        offer = self.personal()
        self.db.commit()
        campaign = create_campaign(self.db, data(discount_offer_id=offer.id), "admin")
        note = self.notes(campaign)[self.users[2].id]
        code = (
            self.db.query(DiscountCode).filter_by(user_id=self.users[2].id).one().code
        )
        # the name stays as typed (escaped braces are not touched), the code appears once
        self.assertEqual(note.message, f"Hi {{discount_code}}, your code: {code}")

    def test_the_campaign_keeps_the_placeholders(self):
        offer = self.personal()
        self.db.commit()
        campaign = create_campaign(self.db, data(discount_offer_id=offer.id), "admin")
        self.assertIn(PLACEHOLDER, campaign.message)
        self.assertEqual(campaign.keyboard, [[BUTTON]])
        self.assertEqual(campaign.discount_offer_id, offer.id)

    # ---- shared codes
    def test_a_shared_offer_sends_the_same_code_and_makes_none(self):
        offer = self.shared()
        before = self.db.query(DiscountCode).count()
        campaign = create_campaign(self.db, data(discount_offer_id=offer.id), "admin")
        self.assertEqual(self.db.query(DiscountCode).count(), before)
        for note in self.notes(campaign).values():
            self.assertIn("your code: NOW_RUZ-20", note.message)
            self.assertEqual(note.keyboard[0][0]["callback_data"], "dc:use:NOW_RUZ-20")

    # ---- failure leaves nothing
    def test_a_failure_after_the_codes_are_issued_leaves_nothing(self):
        offer = self.personal()
        self.db.commit()
        real = campaign_service.render_message
        calls = []

        def boom(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise RuntimeError("insert failed")
            return real(*args, **kwargs)

        with patch.object(campaign_service, "render_message", boom):
            with self.assertRaises(RuntimeError):
                create_campaign(self.db, data(discount_offer_id=offer.id), "admin")
        self.assertEqual(self.db.query(Campaign).count(), 0)
        self.assertEqual(self.db.query(DiscountCode).count(), 0)
        self.assertEqual(self.db.query(Notification).count(), 0)

    def test_the_number_of_queries_does_not_grow_with_recipients(self):
        def selects(extra):
            for _ in range(extra):
                self.make_user()
            self.db.commit()
            offer = self.personal()
            self.db.commit()
            count = []

            def hook(conn, cursor, statement, *a):
                # inserts are one per row on SQLite; reads must not be
                if statement.lstrip().upper().startswith("SELECT"):
                    count.append(statement)

            event.listen(self.engine, "before_cursor_execute", hook)
            try:
                create_campaign(
                    self.db,
                    data(
                        name=f"p{extra}",
                        message=f"x{extra} {PLACEHOLDER}",
                        discount_offer_id=offer.id,
                    ),
                    "admin",
                )
            finally:
                event.remove(self.engine, "before_cursor_execute", hook)
            return len(count)

        few = selects(0)
        many = selects(40)
        self.assertEqual(few, many)

    # ---- which offers may be sent
    def test_unknown_paused_ended_and_used_up_offers_are_refused(self):
        paused = self.shared("PAUSED1", active=False)
        ended = self.shared("ENDED1", ends_at=NOW - timedelta(days=1))
        used = self.shared("USEDUP1", max_uses=1, used_count=1)
        for offer_id in (999, paused.id, ended.id, used.id):
            with self.subTest(offer=offer_id):
                with self.assertRaises(DiscountOfferUnusable):
                    create_campaign(self.db, data(discount_offer_id=offer_id), "admin")
        self.assertEqual(self.db.query(Campaign).count(), 0)

    def test_a_scheduled_offer_can_be_sent(self):
        offer = self.shared("LATER1", starts_at=NOW + timedelta(days=3))
        campaign = create_campaign(self.db, data(discount_offer_id=offer.id), "admin")
        self.assertEqual(campaign.discount_offer_id, offer.id)

    # ---- the duplicate guard
    def test_same_text_with_a_different_offer_is_not_a_duplicate(self):
        one, two = self.shared("CODEONE"), self.shared("CODETWO")
        create_campaign(self.db, data(discount_offer_id=one.id), "admin")
        with self.assertRaises(DuplicateCampaignError):
            create_campaign(self.db, data(discount_offer_id=one.id), "admin")
        create_campaign(self.db, data(discount_offer_id=two.id), "admin")

    # ---- placeholder rules
    def test_the_message_needs_the_placeholder_when_there_is_an_offer(self):
        with self.assertRaises(ValidationError):
            data(message="no code here", discount_offer_id=1)

    def test_no_placeholder_anywhere_without_an_offer(self):
        for fields in (
            dict(),
            dict(keyboard=[[{"text": "x", "callback_data": "dc:use:{discount_code}"}]]),
        ):
            with self.subTest(fields=fields):
                with self.assertRaises(ValidationError):
                    data(**fields)

    def test_only_the_use_button_may_carry_the_placeholder(self):
        for button in (
            {"text": "{discount_code}", "callback_data": "x"},
            {"text": "x", "url": "https://t.me/{discount_code}"},
            {"text": "x", "callback_data": "other:{discount_code}"},
        ):
            with self.subTest(button=button):
                with self.assertRaises(ValidationError):
                    data(keyboard=[[button]], discount_offer_id=1)
        data(keyboard=[[BUTTON]], discount_offer_id=1)

    def test_a_message_at_the_limit_counts_32_characters_per_code(self):
        text = "x" * (4096 - len(PLACEHOLDER) - 32 + 1) + PLACEHOLDER
        with self.assertRaises(ValidationError):
            data(message=text, discount_offer_id=1)
        data(
            message="x" * (4096 - 32 - len(PLACEHOLDER)) + PLACEHOLDER,
            discount_offer_id=1,
        )

    # ---- test send
    def test_a_test_send_uses_the_shared_code_or_a_sample_and_creates_nothing(self):
        shared = self.shared()
        personal = self.personal()
        self.db.commit()
        codes_before = self.db.query(DiscountCode).count()
        for offer, expected in ((shared, "NOW_RUZ-20"), (personal, "SAMPLE-CODE")):
            with (
                patch.object(campaign_service.utils, "bot") as bot,
                patch.object(campaign_service, "TELEGRAM_ADMIN_ID", 1),
            ):
                result = send_test(data(discount_offer_id=offer.id), db=self.db)
            self.assertIsNone(result)
            text = bot.send_message.call_args.kwargs["text"]
            self.assertIn(f"your code: {expected}", text)
            markup = bot.send_message.call_args.kwargs["reply_markup"]
            self.assertIn(f"dc:use:{expected}", str(markup.to_json()))
        self.assertEqual(self.db.query(DiscountCode).count(), codes_before)
        self.assertEqual(self.db.query(Campaign).count(), 0)

    # ---- unchanged behaviour
    def test_a_campaign_without_an_offer_is_as_before(self):
        campaign = create_campaign(
            self.db,
            data(
                message="Hi {first_name}",
                keyboard=[[{"text": "Buy", "callback_data": "buy_service"}]],
            ),
            "admin",
        )
        self.assertIsNone(campaign.discount_offer_id)
        self.assertEqual(self.db.query(DiscountCode).count(), 0)
        self.assertEqual(self.notes(campaign)[self.users[0].id].message, "Hi Ali")

    def test_cancelling_leaves_unsent_codes_unused_and_uncounted(self):
        from src.discount import service as discount_service
        from src.notification.schemas import NotificationStatus

        offer = self.personal()
        self.db.commit()
        campaign = create_campaign(self.db, data(discount_offer_id=offer.id), "admin")
        sent = self.notes(campaign)[self.users[0].id]
        sent.status = NotificationStatus.sent
        self.db.commit()
        campaign_service.cancel_campaign(self.db, campaign)
        self.assertEqual(
            self.db.query(DiscountCode).filter_by(offer_id=offer.id).count(), 3
        )
        results = discount_service.offer_results(self.db, offer)
        self.assertEqual((results["codes_sent"], results["uses"]), (1, 0))
