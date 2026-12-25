"""Two admins at the same moment: owners demoting each other, one link code used twice.
Needs a migrated, throwaway PostgreSQL in TEST_POSTGRES_URL: SQLite has no row locks."""

import os
import threading
import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.admins import link, service
from src.admins.models import AdminAccount, AdminAuditLog, AdminLinkCode
from tests.admin_db import make_admin

URL = os.environ.get("TEST_POSTGRES_URL")


@unittest.skipUnless(URL, "TEST_POSTGRES_URL is not set")
class LastOwnerRaceTest(unittest.TestCase):
    def test_one_owner_is_left(self):
        engine = create_engine(URL)
        self.addCleanup(engine.dispose)
        new_session = sessionmaker(bind=engine, expire_on_commit=False)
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
        new_session = sessionmaker(bind=engine, expire_on_commit=False)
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


if __name__ == "__main__":
    unittest.main()
