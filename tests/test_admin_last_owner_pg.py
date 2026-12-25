"""Two at the same moment: owners demoting each other, a link code or a password reset.
Needs a migrated, throwaway PostgreSQL in TEST_POSTGRES_URL: SQLite has no row locks."""

import os
import threading
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.admins import link, service
from src.admins.models import AdminAccount, AdminAuditLog, AdminLinkCode
from src.admins.passwords import check_password
from src.admins.throttle import Throttle
from src.database import SESSION_OPTIONS
from tests.admin_db import PASSWORD, make_admin

URL = os.environ.get("TEST_POSTGRES_URL")


@unittest.skipUnless(URL, "TEST_POSTGRES_URL is not set")
class LastOwnerRaceTest(unittest.TestCase):
    def test_one_owner_is_left(self):
        engine = create_engine(URL)
        self.addCleanup(engine.dispose)
        new_session = sessionmaker(bind=engine, **SESSION_OPTIONS)
        with new_session() as db:
            self.assertEqual(db.query(AdminAccount).count(), 0, "not a throwaway one")
        for _ in range(10):
            with new_session() as db:
                ids = [make_admin(db, name).id for name in ("one", "two")]
            self.race(new_session, ids)
            with new_session() as db:
                owners = db.query(AdminAccount).filter_by(role="owner", enable=True)
                left = owners.count()
                db.query(AdminAuditLog).delete()
                db.query(AdminAccount).delete()
                db.commit()
            self.assertEqual(left, 1)
            self.assertEqual(sorted(self.results), [200, 409])

    def race(self, new_session, ids):
        self.results = []
        barrier = threading.Barrier(2)

        def demote(actor_id, target_id):
            with new_session() as db:
                # what a request has already read when it gets here
                db.query(AdminAccount).all()
                barrier.wait()
                try:
                    service.change_admin(
                        db,
                        target_id,
                        {"role": "admin"},
                        actor_id=actor_id,
                        ip="1.1.1.1",
                    )
                    self.results.append(200)
                except HTTPException as error:
                    self.results.append(error.status_code)

        threads = [
            threading.Thread(target=demote, args=pair) for pair in (ids, ids[::-1])
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)


@unittest.skipUnless(URL, "TEST_POSTGRES_URL is not set")
class LinkCodeRaceTest(unittest.TestCase):
    def test_one_code_links_one_account(self):
        engine = create_engine(URL)
        self.addCleanup(engine.dispose)
        new_session = sessionmaker(bind=engine, **SESSION_OPTIONS)
        with new_session() as db:
            self.assertEqual(db.query(AdminAccount).count(), 0, "not a throwaway one")
        for _ in range(10):
            with new_session() as db:
                admin_id = make_admin(db, "one").id
                code = link.create_code(db, admin_id)
            linked, refused = [], []
            barrier = threading.Barrier(2)

            def redeem(telegram_id):
                with new_session() as db:
                    barrier.wait()
                    try:
                        linked.append(link.redeem(db, code, telegram_id, None).new_id)
                    except link.BadCode:
                        refused.append(telegram_id)

            threads = [threading.Thread(target=redeem, args=(n,)) for n in (20, 30)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(30)
            with new_session() as db:
                saved = db.get(AdminAccount, admin_id).telegram_id
                make_admin(db, "two", telegram_id=40)
                code = link.create_code(db, admin_id)
                with self.assertRaises(link.AlreadyLinked):
                    link.redeem(db, code, 40, None)
                for model in (AdminAuditLog, AdminLinkCode, AdminAccount):
                    db.query(model).delete()
                db.commit()
            self.assertEqual((len(linked), len(refused)), (1, 1))
            self.assertEqual([saved], linked)


@unittest.skipUnless(URL, "TEST_POSTGRES_URL is not set")
class ResetRaceTest(unittest.TestCase):
    """What a thief has under way must not outlive the reset of the password."""

    def setUp(self):
        engine = create_engine(URL)
        self.addCleanup(engine.dispose)
        self.new_session = sessionmaker(bind=engine, **SESSION_OPTIONS)
        with self.new_session() as db:
            self.assertEqual(db.query(AdminAccount).count(), 0, "not a throwaway one")
            self.boss_id = make_admin(db, "boss").id
            self.nima_id = make_admin(db, "nima", role="admin").id
        self.addCleanup(self.empty)
        patcher = patch.object(service, "throttle", Throttle())
        patcher.start()
        self.addCleanup(patcher.stop)

    def empty(self):
        with self.new_session() as db:
            for model in (AdminAuditLog, AdminLinkCode, AdminAccount):
                db.query(model).delete()
            db.commit()

    def reset(self):
        with self.new_session() as db:
            service.reset_password(db, self.nima_id, actor_id=self.boss_id, ip="1")

    def test_a_password_change_under_way(self):
        reset = threading.Thread(target=self.reset)
        hash_password = service.hash_password

        def hash_during_a_reset(password):
            if password == "the password of a thief":
                reset.start()
                reset.join(2)  # it finishes now, or waits for this change
            return hash_password(password)

        with patch.object(service, "hash_password", hash_during_a_reset):
            with self.new_session() as db:
                service.change_password(
                    db, self.nima_id, PASSWORD, "the password of a thief", ip="2"
                )
            reset.join(30)
        with self.new_session() as db:
            row = db.get(AdminAccount, self.nima_id)
            self.assertTrue(row.must_change_password)
            self.assertFalse(
                check_password("the password of a thief", row.hashed_password)
            )

    def test_two_owners_reset_each_other(self):
        with self.new_session() as db:
            other_id = make_admin(db, "other").id
        for _ in range(20):
            barrier, errors = threading.Barrier(2), []

            def reset(actor_id, target_id):
                with self.new_session() as db:
                    barrier.wait()
                    try:
                        service.reset_password(db, target_id, actor_id=actor_id, ip="1")
                    except Exception as error:
                        errors.append(error)

            pair = (self.boss_id, other_id)
            threads = [
                threading.Thread(target=reset, args=ids) for ids in (pair, pair[::-1])
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(30)
            self.assertEqual(errors, [])

    def test_a_link_code_used_while_the_admin_is_disabled(self):
        with self.new_session() as db:
            code = link.create_code(db, self.nima_id)
        results = []

        def redeem():
            with self.new_session() as db:
                try:
                    results.append(link.redeem(db, code, 20, None))
                except Exception as error:
                    results.append(type(error))

        redeeming = threading.Thread(target=redeem)
        cancel_codes = service.cancel_codes

        def cancel_during_a_redeem(db, admin_id):
            cancel_codes(db, admin_id)
            redeeming.start()
            redeeming.join(1)  # it waits for the disabling

        with patch.object(service, "cancel_codes", cancel_during_a_redeem):
            with self.new_session() as db:
                service.change_admin(
                    db, self.nima_id, {"enable": False}, actor_id=self.boss_id, ip="1"
                )
        redeeming.join(30)
        self.assertEqual(results, [link.BadCode])

    def test_a_link_code_used_during_a_reset(self):
        for _ in range(20):
            with self.new_session() as db:
                code = link.create_code(db, self.nima_id)
            barrier, errors = threading.Barrier(2), []

            def run(work):
                barrier.wait()
                try:
                    work()
                except link.BadCode:
                    pass
                except Exception as error:
                    errors.append(error)

            def redeem():
                with self.new_session() as db:
                    link.redeem(db, code, 20, None)

            threads = [
                threading.Thread(target=run, args=(work,))
                for work in (redeem, self.reset)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(30)
            self.assertEqual(errors, [])
            with self.new_session() as db:
                self.assertIsNone(db.get(AdminAccount, self.nima_id).telegram_id)

    def test_other_spellings_of_a_name_share_its_limit(self):
        # PostgreSQL may turn the capital I with a dot into a plain i, Python does not
        statuses = []
        with self.new_session() as db:
            if service.find_by_username(db, "N\u0130MA") is None:
                self.skipTest("this database keeps the two apart")
            for i in range(51):
                name = "nima" if i % 2 else "N\u0130MA"
                with self.assertRaises(HTTPException) as ctx:
                    service.sign_in(db, name, "wrong", f"10.0.0.{i}")
                statuses.append(ctx.exception.status_code)
        self.assertEqual(statuses, [401] * 50 + [429])


if __name__ == "__main__":
    unittest.main()
