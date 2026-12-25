"""Two owners demoting each other at the same moment. Needs a migrated, throwaway
PostgreSQL in TEST_POSTGRES_URL: SQLite has no row locks."""

import os
import threading
import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.admins import service
from src.admins.models import AdminAccount, AdminAuditLog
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


if __name__ == "__main__":
    unittest.main()
