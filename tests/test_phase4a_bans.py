"""Phase 4A (X-05): a banned customer's services are turned off, orders and
top-ups are refused, paid orders wait, and lifting the ban turns the services
the ban disabled back on."""

import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from sqlalchemy import update

from src import config
from src.accounts.models import Account
from src.commerce import router as commerce_router
from src.commerce import service as commerce_service
from src.commerce.exc import UserBannedError
from src.commerce.models import Order, Payment, Transaction
from src.commerce.schemas import (
    OrderCreate,
    OrderStatus,
    PaymentWithOrderCreate,
)
from src.jobs import account_jobs, order_jobs
from src.notification.models import Notification
from src.notification.schemas import NotificationType
from src.telegram import utils
from src.telegram.user import messages
from src.topup import flow, service as topup_service
from src.users.models import User
from tests.test_phase1_bot_conversation import ADMIN, BotCase, CHAT
from tests.test_phase1_jobs_capacity import _Db
from tests.test_phase3_jobs import _Case


def set_banned(db, banned=True, user_id=1):
    # SQL only: the User object the session holds stays as it was, like a long job
    db.execute(
        update(User)
        .where(User.id == user_id)
        .values(banned=banned)
        .execution_options(synchronize_session=False)
    )
    db.commit()


class _BanCase(_Case):
    def setUp(self):
        super().setUp()
        for module in (account_jobs, order_jobs):
            patcher = patch.object(module, "GetDB", _Db(self.db))
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(order_jobs.utils, "send_message_to_admin")
        self.admin_alert = patcher.start()
        self.addCleanup(patcher.stop)

    def row(self, account):
        self.db.expire_all()
        return self.db.get(Account, account.id)

    def ban_notes(self):
        return [
            n
            for n in self.notifications(type=NotificationType.account)
            if n.message == messages.banned_note()
        ]


class BanReviewTest(_BanCase):
    def test_ban_disables_marks_and_sends_one_note_for_three_services(self):
        accounts = [self.account() for _ in range(3)]
        set_banned(self.db)
        account_jobs.review_accounts()
        for account in accounts:
            row = self.row(account)
            self.assertFalse(row.enable)
            self.assertTrue(row.disabled_by_ban)
        self.assertEqual(len(self.ban_notes()), 1)
        self.assertEqual(len(self.notifications()), 1)
        account_jobs.review_accounts()  # nothing more to do: no second note
        self.assertEqual(len(self.ban_notes()), 1)

    def test_unban_turns_back_on_only_what_the_ban_disabled(self):
        marked = self.account()
        by_admin = self.account(enable=False)  # off before the ban
        set_banned(self.db)
        account_jobs.review_accounts()
        self.assertFalse(self.row(by_admin).disabled_by_ban)
        set_banned(self.db, False)
        account_jobs.review_accounts()
        self.assertTrue(self.row(marked).enable)
        self.assertFalse(self.row(marked).disabled_by_ban)
        self.assertFalse(self.row(by_admin).enable)

    def test_time_keeps_running_and_an_ended_service_ends_with_the_usual_message(self):
        account = self.account(expired_at=datetime.utcnow() + timedelta(hours=1))
        set_banned(self.db)
        account_jobs.review_accounts()
        self.db.execute(
            update(Account).values(expired_at=datetime.utcnow() - timedelta(hours=1))
        )
        self.db.commit()
        set_banned(self.db, False)
        account_jobs.review_accounts()
        self.assertFalse(self.row(account).enable)  # restored, then ended
        self.assertFalse(self.row(account).disabled_by_ban)
        notes = self.notifications(type=NotificationType.account)
        self.assertEqual(len(notes), 2)  # the ban note and the ended-service one
        self.assertEqual(len(self.ban_notes()), 1)

    def test_a_service_an_admin_turns_on_during_the_ban_is_turned_off_again(self):
        account = self.account()
        set_banned(self.db)
        account_jobs.review_accounts()
        self.db.execute(update(Account).values(enable=True))
        self.db.commit()
        account_jobs.review_accounts()
        self.assertFalse(self.row(account).enable)

    def test_a_reserve_is_untouched_through_ban_and_unban(self):
        account = self.account(enable=False)
        order = self.paid_order(account=account)
        set_banned(self.db)
        account_jobs.review_accounts()
        set_banned(self.db, False)
        account_jobs.review_accounts()
        self.db.expire_all()
        self.assertEqual(self.db.get(Order, order.id).status, OrderStatus.paid)

    def test_an_unmarked_service_of_a_banned_customer_is_not_expired_twice(self):
        account = self.account(expired_at=datetime.utcnow() - timedelta(hours=1))
        set_banned(self.db)
        account_jobs.review_accounts()
        # the ban came first: no "service ended" message, only the ban note
        self.assertEqual(len(self.notifications()), 1)
        self.assertTrue(self.row(account).disabled_by_ban)

    def test_a_failing_service_does_not_stop_the_others(self):
        broken = self.account(user_id=None, expired_at=datetime.utcnow() - timedelta(1))
        ok = self.account()
        set_banned(self.db)
        account_jobs.review_accounts()
        self.assertTrue(self.row(ok).disabled_by_ban)
        self.assertIsNotNone(self.row(broken))  # no customer: it fails alone

    def test_a_marked_service_without_a_customer_is_restored(self):
        account = self.account(user_id=None, enable=False, disabled_by_ban=True)
        account_jobs.review_accounts()
        self.assertTrue(self.row(account).enable)


class BanReviewDeletedRowTest(_BanCase):
    def test_a_row_deleted_after_the_list_is_read_does_not_stop_the_rest(self):
        first = self.account().id
        gone_id = self.account().id
        last = self.account()
        set_banned(self.db)
        real = account_jobs._review_account
        calls = []

        def review(db, account, now, banned_users):
            if not calls:  # the next row disappears while the pass is running
                db.execute(Account.__table__.delete().where(Account.id == gone_id))
                db.commit()
            calls.append(account.id)
            return real(db, account, now, banned_users)

        with patch.object(account_jobs, "_review_account", review):
            account_jobs.review_accounts()
        self.assertEqual(calls, [first, last.id])
        self.assertTrue(self.row(last).disabled_by_ban)


class BanHoldTest(_BanCase):
    def test_paid_orders_wait_for_a_banned_customer_with_no_notice(self):
        account = self.account(enable=False)
        order = self.paid_order(account=account)
        # the job holds an old User object: the ban is only in the database
        self.db.get(User, 1)
        set_banned(self.db)
        with patch.object(order_jobs, "update_account") as update_account:
            order_jobs.process_paid_orders()
        update_account.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.db.get(Order, order.id).status, OrderStatus.paid)
        self.assertEqual(self.notifications(), [])
        self.admin_alert.assert_not_called()

    def test_no_capacity_notice_goes_out_during_a_ban(self):
        self.db.query(User).filter_by(id=1).update({"banned": True})
        self.db.execute(order_jobs.HostZone.__table__.update().values(max_account=0))
        self.paid_order()  # a new service waits for a zone with room
        self.db.commit()
        order_jobs.process_paid_orders()
        self.assertEqual(self.notifications(), [])
        self.admin_alert.assert_not_called()

    def test_a_service_with_the_mark_is_not_used_up_right_after_the_ban(self):
        # the ban is lifted but the review job has not turned the service on yet
        account = self.account(enable=False, disabled_by_ban=True)
        self.paid_order(account=account)
        with patch.object(order_jobs, "update_account") as update_account:
            order_jobs.process_paid_orders()
        update_account.assert_not_called()

    def test_a_customer_who_is_not_banned_still_gets_the_reserve(self):
        account = self.account(enable=False)
        order = self.paid_order(account=account)

        def start(db, db_account, modify, db_host_zone):
            db_account.enable = True
            db.commit()
            return db_account

        with (
            patch.object(
                order_jobs, "update_account", side_effect=start
            ) as update_account,
            patch.object(order_jobs, "reset_traffic"),
        ):
            order_jobs.process_paid_orders()
        update_account.assert_called_once()
        self.db.expire_all()
        self.assertEqual(self.db.get(Order, order.id).status, OrderStatus.completed)


class BanRemovalTest(_BanCase):
    def setUp(self):
        super().setUp()
        self.now = datetime.utcnow()

    def old_test_account(self, **fields):
        fields.setdefault("email", f"{config.TEST_ACCOUNT_EMAIL_PREFIX}{self._seq + 1}")
        return self.account(
            enable=False, modified_at=self.now - timedelta(days=30), **fields
        )

    def exists(self, account):
        self.db.expire_all()
        return self.db.get(Account, account.id) is not None

    def test_a_disabled_service_of_a_banned_customer_is_not_removed(self):
        banned = self.old_test_account()
        free = self.old_test_account(user_id=None)
        other = self.old_test_account()
        set_banned(self.db)
        account_jobs.remove_disabled_accounts(7, now=self.now)
        self.assertTrue(self.exists(banned))
        self.assertTrue(self.exists(other))
        self.assertFalse(self.exists(free))  # no customer: removed as before
        set_banned(self.db, False)
        account_jobs.remove_disabled_accounts(7, now=self.now)
        self.assertFalse(self.exists(banned))

    def test_a_lifted_ban_not_yet_applied_holds_removal(self):
        # the customer is no longer banned, but the review job has not run yet
        marked = self.old_test_account(disabled_by_ban=True)
        unused = self.account(
            email=f"{config.TEST_ACCOUNT_EMAIL_PREFIX}zzz",
            modified_at=self.now - timedelta(days=30),
            disabled_by_ban=True,
        )
        account_jobs.remove_disabled_accounts(7, now=self.now)
        account_jobs.remove_unused_test_accounts(7)
        self.assertTrue(self.exists(marked))
        self.assertTrue(self.exists(unused))

    def test_an_unused_test_service_of_a_banned_customer_is_kept(self):
        kept = self.account(
            email=f"{config.TEST_ACCOUNT_EMAIL_PREFIX}abc",
            modified_at=self.now - timedelta(days=30),
        )
        set_banned(self.db)
        account_jobs.remove_unused_test_accounts(7)
        self.assertTrue(self.exists(kept))
        set_banned(self.db, False)
        account_jobs.remove_unused_test_accounts(7)
        self.assertFalse(self.exists(kept))


class BanOrderTest(_BanCase):
    def place(self, user, **kw):
        return commerce_service.create_order(
            db=self.db,
            db_user=user,
            db_service=self.db.get(commerce_service.Service, 1),
            order=OrderCreate(user_id=1, status=OrderStatus.paid),
            **kw,
        )

    def test_create_order_refuses_a_banned_customer_even_with_an_old_object(self):
        user = self.db.get(User, 1)
        set_banned(self.db)
        with self.assertRaises(UserBannedError):
            self.place(user)
        self.assertEqual(self.db.query(Order).count(), 0)
        self.assertEqual(self.db.query(Transaction).count(), 0)
        self.assertEqual(self.db.get(User, 1).balance, 250000)

    def test_create_order_still_works_for_others(self):
        order = self.place(self.db.get(User, 1))
        self.assertEqual(order.status, OrderStatus.paid)

    def test_the_panel_gets_a_clear_4xx_and_no_payment_is_left_behind(self):
        set_banned(self.db)
        user = self.db.get(User, 1)
        payload = PaymentWithOrderCreate(user_id=1, service_id=1)
        with self.assertRaises(HTTPException) as ctx:
            commerce_router.add_payment_with_order(
                payload, db=self.db, admin=SimpleNamespace(username="boss")
            )
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("banned", ctx.exception.detail)
        self.assertEqual(self.db.query(Payment).count(), 0)
        self.assertEqual(self.db.query(Order).count(), 0)
        with self.assertRaises(HTTPException) as ctx:
            commerce_router.add_order(
                OrderCreate(user_id=user.id, service_id=1, status=OrderStatus.paid),
                db=self.db,
                admin=SimpleNamespace(username="boss"),
            )
        self.assertEqual(ctx.exception.status_code, 409)

    def test_the_free_test_service_is_refused_too(self):
        set_banned(self.db)
        with self.assertRaises(UserBannedError):
            self.place(self.db.get(User, 1))


class BanBotTest(BotCase):
    """The bot: one note for anything, support still works, top-up is refused."""

    def setUp(self):
        super().setUp()
        patcher = patch.object(utils, "add_or_get_user", self._user)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ban()

    def _user(self, **kw):
        self.db.expire_all()
        user = self.db.get(User, 1)
        return SimpleNamespace(
            id=1,
            telegram_chat_id=CHAT,
            accounts=[],
            force_join_channel=True,
            balance_readable=0,
            banned=user.banned,
        )

    def ban(self, banned=True):
        self.db.execute(update(User).values(banned=banned))
        self.db.commit()

    def test_a_message_gets_the_note_once_and_nothing_else_runs(self):
        for text in (
            "hello",
            "/start",
            "💰 افزایش موجودی",
            "🛍 خرید یا تمدید سرویس",
        ):
            self.bot.send_message.reset_mock()
            self.send(text)
            self.assertEqual(self.texts(), [messages.banned_note()], text)

    def test_a_button_is_answered_and_gets_the_note_once(self):
        for data in ("account_detail:1", "buy_service_step_2:1:0:1000", "tu:dest:5"):
            self.bot.send_message.reset_mock()
            self.bot.answer_callback_query.reset_mock()
            self.press(data)
            self.assertEqual(self.texts(), [messages.banned_note()], data)
            self.assertEqual(self.bot.answer_callback_query.call_count, 1, data)
            self.bot.edit_message_text.assert_not_called()

    def test_support_still_works(self):
        self.send("💭 پشتیبانی آنلاین")
        self.assertNotIn(messages.banned_note(), self.texts())
        self.assertEqual(len(self.texts()), 1)
        self.assertIn("support_admin", self.texts()[0])

    def test_the_note_has_the_support_link(self):
        self.assertIn("t.me/support_admin", messages.banned_note())

    def test_the_unbanned_customer_is_served_as_before(self):
        self.ban(False)
        self.send("hello")
        self.assertNotIn(messages.banned_note(), self.texts())

    def test_a_topup_started_before_the_ban_ends_at_the_amount_step(self):
        self.ban(False)
        self.start_step("ENTER_AMOUNT", {"account_id": 5})
        self.ban()
        self.topup.topup_amount(
            SimpleNamespace(
                chat=SimpleNamespace(id=CHAT),
                text="100000",
                from_user=SimpleNamespace(id=CHAT),
            )
        )
        self.assertEqual(self.texts(), [messages.banned_note()])
        self.assertIsNone(self.step())

    def test_submit_topup_refuses_a_banned_customer_even_with_a_stale_view(self):
        self.ban(False)
        self.start_step("UPLOAD_RECEIPT")
        self.ban()
        # the handler's own check passes (an old view of the user); the service refuses
        with patch.object(
            utils, "add_or_get_user", return_value=SimpleNamespace(id=1, banned=False)
        ):
            self.send_photo()
        self.assertEqual(self.payments(), [])
        self.assertIn(messages.banned_note(), self.texts())
        self.assertIsNone(self.step())

    def test_submit_topup_service_raises_and_keeps_the_step(self):
        self.ban(False)
        self.start_step("UPLOAD_RECEIPT")
        self.ban()
        with self.assertRaises(topup_service.UserBanned):
            topup_service.submit_topup(
                self.db,
                chat_id=CHAT,
                user_id=1,
                account_id=5,
                submitted_amount=1000,
                receipt_file_id="f",
                receipt_fingerprint="x",
            )
        self.assertEqual(self.payments(), [])

    def test_a_renewal_from_an_old_button_shows_a_readable_refusal(self):
        self.ban(False)  # the gate lets it in: the order check is the second line
        call = SimpleNamespace(
            id="c",
            data="buy_service_step_2:1:0",
            from_user=SimpleNamespace(id=CHAT),
            message=SimpleNamespace(message_id=1, chat=SimpleNamespace(id=CHAT)),
        )
        with (
            patch.object(
                utils, "get_service", return_value=SimpleNamespace(enable=True, id=1)
            ),
            patch.object(utils, "place_paid_order_once", side_effect=UserBannedError()),
        ):
            self.user.buy_service_step_2(call)
        kwargs = self.bot.edit_message_text.call_args.kwargs
        self.assertEqual(kwargs["text"], messages.banned_note())
        self.assertEqual(self.bot.answer_callback_query.call_count, 1)

    def test_the_free_test_is_refused_with_the_note_and_no_admin_alert(self):
        self.ban(False)
        message = SimpleNamespace(
            message_id=3,
            chat=SimpleNamespace(id=CHAT),
            from_user=SimpleNamespace(id=CHAT, full_name="Ali"),
        )
        with (
            patch.object(self.user.config, "TEST_SERVICE_ID", 2),
            patch.object(utils, "allow_to_get_new_test_service", return_value=True),
            patch.object(utils, "place_paid_order", side_effect=UserBannedError()),
            patch.object(utils, "send_message_to_admin") as alert,
        ):
            self.user.get_test_service(message)
        alert.assert_not_called()
        self.assertEqual(self.texts()[-1], messages.banned_note())


if __name__ == "__main__":
    unittest.main()
