"""X-01: a Telegram username held by another row must not lock the customer out."""

import unittest
from uuid import uuid4
from types import SimpleNamespace
from unittest import mock

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from src.accounts.models import Account
from src.referral.models import Referral
from src.telegram import utils
from src.users import service as user_service
from src.users.models import User
from src.users.schemas import UserCreate
from tests.referral_db import make_engine


class _SameSession:
    def __init__(self, session):
        self.session = session

    def __enter__(self):
        return self.session

    def __exit__(self, *exc):
        return False


def tg(chat_id, username, first_name="Ali"):
    return SimpleNamespace(
        id=chat_id, username=username, first_name=first_name, last_name=None
    )


class UsernameCase(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.addCleanup(self.engine.dispose)
        self.db = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )()
        self.addCleanup(self.db.close)
        patcher = mock.patch.object(utils, "GetDB", lambda: _SameSession(self.db))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _row(self, username, chat_id=None, tg_username=None, balance=0):
        user = User(
            username=username,
            telegram_chat_id=chat_id,
            telegram_username=tg_username,
            hashed_password="x",
            balance=balance,
        )
        self.db.add(user)
        self.db.commit()
        return user

    def _by_chat(self, chat_id):
        return self.db.query(User).filter(User.telegram_chat_id == chat_id).one()


class TestTakeover(UsernameCase):
    def test_new_customer_with_clashing_telegram_username(self):
        old = self._row("old_one", 1, "alice", balance=5000)
        result = utils.add_or_get_user(tg(2, "alice"))
        self.assertIsNotNone(result)  # was None before the fix
        self.assertEqual(result.telegram_username, "alice")
        self.db.refresh(old)
        self.assertIsNone(old.telegram_username)
        self.assertEqual(
            (old.username, old.telegram_chat_id, old.balance), ("old_one", 1, 5000)
        )

    def test_new_customer_with_clashing_internal_username(self):
        self._row("alice", 1, None)
        result = utils.add_or_get_user(tg(222, "alice"))
        self.assertIsNotNone(result)
        self.assertEqual(result.username, "222")  # ID based fallback
        self.assertEqual(result.telegram_chat_id, 222)

    def test_fallback_taken_too(self):
        self._row("alice", 1, None)
        self._row("222", 3, None)
        self._row("tg_222", 4, None)
        result = utils.add_or_get_user(tg(222, "alice"))
        self.assertEqual(result.username, "tg_222_2")

    def test_existing_customer_takes_over_name_and_old_row_can_return(self):
        mine = self._row("me_user", 1, "old_name")
        other = self._row("other_user", 2, "taken", balance=900)
        acc = Account(
            user_id=other.id,
            email="e@x",
            uuid=str(uuid4()),
            host_zone_id=1,
            data_limit=100,
        )
        self.db.add(acc)
        self.db.commit()

        result = utils.add_or_get_user(tg(1, "taken"))
        self.assertEqual(result.id, mine.id)
        self.assertEqual(result.username, "me_user")  # internal name untouched
        self.assertEqual(result.telegram_username, "taken")
        self.db.refresh(other)
        self.assertIsNone(other.telegram_username)
        self.assertEqual((other.balance, other.telegram_chat_id), (900, 2))
        self.assertEqual(len(other.accounts), 1)

        # the old holder comes back under a new name: no clash, nothing moves
        back = utils.add_or_get_user(tg(2, "brand_new"))
        self.assertEqual(back.id, other.id)
        self.assertEqual(back.telegram_username, "brand_new")
        self.assertEqual(back.balance, 900)
        self.assertEqual(self._by_chat(1).telegram_username, "taken")

    def test_swap_names(self):
        self._row("u_a", 1, "name_a")
        self._row("u_b", 2, "name_b")
        utils.add_or_get_user(tg(1, "name_b"))  # a takes b's name
        utils.add_or_get_user(tg(2, "name_a"))  # b takes a's old name
        self.assertEqual(self._by_chat(1).telegram_username, "name_b")
        self.assertEqual(self._by_chat(2).telegram_username, "name_a")

    def test_case_differing_name_is_not_touched(self):
        # exact match, like the unique constraint: "Alice" and "alice" can coexist
        old = self._row("old_one", 1, "Alice")
        utils.add_or_get_user(tg(2, "alice"))
        self.db.refresh(old)
        self.assertEqual(old.telegram_username, "Alice")

    def test_users_without_username_do_not_clash(self):
        first = utils.add_or_get_user(tg(10, None))
        second = utils.add_or_get_user(tg(11, ""))
        again = utils.add_or_get_user(tg(10, None))
        self.assertEqual(len({first.id, second.id}), 2)
        self.assertEqual(again.id, first.id)
        for chat in (10, 11):
            self.assertIsNone(self._by_chat(chat).telegram_username)

    def test_no_match_by_username_alone(self):
        # a stranger with a name equal to someone's internal username is not them
        mine = self._row("alice", 1, None, balance=700)
        result = utils.add_or_get_user(tg(2, "alice"))
        self.assertNotEqual(result.id, mine.id)
        self.assertEqual(result.balance_readable, "0")

    def test_screens_load_after_takeover(self):
        old = self._row("old_one", 1, "alice")
        self.db.add(
            Account(
                user_id=old.id,
                email="e@x",
                uuid=str(uuid4()),
                host_zone_id=1,
                data_limit=100,
            )
        )
        self.db.commit()
        result = utils.add_or_get_user(tg(2, "alice"))
        self.assertEqual(result.accounts, [])  # My Services reads this
        self.assertEqual(result.balance_readable, "0")  # profile / top-up read this
        self.assertEqual(utils.add_or_get_user(tg(1, "other_name")).id, old.id)


class TestRaceAndReferral(UsernameCase):
    def test_race_on_insert_retries_and_returns_the_row(self):
        real = user_service.create_user
        calls = []

        def racing_create(db, user):
            if not calls:  # the other message wins the insert first
                calls.append(1)
                self.db.add(
                    User(username="winner", telegram_chat_id=5, hashed_password="x")
                )
                self.db.commit()
            return real(db=db, user=user)

        with mock.patch.object(user_service, "create_user", racing_create):
            result = utils.add_or_get_user(tg(5, "racer"))
        self.assertIsNotNone(result)
        self.assertEqual(
            self.db.query(User).filter(User.telegram_chat_id == 5).count(), 1
        )
        self.assertEqual(result.telegram_chat_id, 5)

    def test_persistent_failure_does_not_loop(self):
        create = mock.Mock(side_effect=IntegrityError("x", {}, Exception("boom")))
        with mock.patch.object(user_service, "create_user", create):
            self.assertIsNone(utils.add_or_get_user(tg(6, "nobody")))
        self.assertEqual(create.call_count, 2)

    def test_failed_commit_does_not_leave_old_row_cleared(self):
        old = self._row("old_one", 1, "alice")
        boom = mock.Mock(side_effect=IntegrityError("x", {}, Exception("boom")))
        with mock.patch.object(user_service, "create_user", boom):
            utils.add_or_get_user(tg(2, "alice"))
        self.db.expire_all()
        self.assertEqual(self.db.get(User, old.id).telegram_username, "alice")

    def test_referral_recorded_once_even_after_retry(self):
        inviter = self._row("inviter", 1, None)
        real = user_service.create_user
        calls = []

        def flaky_create(db, user):
            if not calls:
                calls.append(1)
                raise IntegrityError("x", {}, Exception("race"))
            return real(db=db, user=user)

        with mock.patch.object(user_service, "create_user", flaky_create):
            result = utils.add_or_get_user(tg(2, "friend"), referral_user=inviter)
        rows = self.db.query(Referral).filter(Referral.friend_id == result.id).all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].inviter_id, inviter.id)
        # a returning customer never registers again
        utils.add_or_get_user(tg(2, "friend"), referral_user=inviter)
        self.assertEqual(self.db.query(Referral).count(), 1)


class TestPanelUnchanged(UsernameCase):
    def test_admin_create_with_taken_names_still_conflicts(self):
        self._row("someone", 1, "alice")
        for kwargs in (
            {"username": "someone"},
            {"username": "fresh", "telegram_username": "alice"},
        ):
            with self.assertRaises(IntegrityError):
                user_service.create_user(
                    self.db, UserCreate(password="secret12", **kwargs)
                )
            self.db.rollback()
        self.assertEqual(
            self.db.query(User)
            .filter(User.telegram_username == "alice")
            .one()
            .username,
            "someone",
        )

    def test_admin_update_never_steals_a_name(self):
        self._row("someone", 1, "alice")
        other = self._row("other_one", 2, None)
        modify = SimpleNamespace(
            username="other_one",
            first_name=None,
            last_name=None,
            description=None,
            telegram_chat_id=2,
            telegram_username="alice",
            phone_number=None,
            enable=True,
            banned=False,
            force_join_channel=True,
        )
        with self.assertRaises(IntegrityError):
            user_service.update_user(self.db, other, modify)
        self.db.rollback()
        self.assertEqual(self._by_chat(1).telegram_username, "alice")


if __name__ == "__main__":
    unittest.main()
