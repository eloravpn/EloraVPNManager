"""Hash what the subscription link answers in each host zone.

Run it before and after a change to how links are built: equal lines mean the
links did not change. It only reads the database, and the output holds no link,
name or address.

What equal lines do not say:
- resolve=true and disabled configs, inbounds or hosts are not covered
- a "no account" zone is not checked, and lines=0 for a --q proves nothing
- hosts, inbounds and configs must not be edited between the two runs
- a link that cannot be written is left out: lines= then counts one link less
A difference may not be real: on PostgreSQL, configs of one zone with the same
remark have no fixed order, so check for duplicate remarks first.

    python scripts/subscription_fingerprint.py [--q TEXT ...]

Use the same --q texts in the same order both times: they are printed as numbers.
"""

import argparse
import hashlib
import logging
import os
import sys
from typing import List, Sequence

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# `src` is imported inside the functions: importing it reads .env and the
# database, which --help must not do.


def fingerprint(db, queries: Sequence[str] = ()) -> List[str]:
    from src.accounts.models import Account
    from src.hosts.models import HostZone
    from src.subscription.router import sub

    options = [
        ("plain", {}),
        ("develop", {"develop": True}),
        ("address", {"address": "192.0.2.1"}),
    ] + [(f"q={n}", {"q": text}) for n, text in enumerate(queries, 1)]

    lines = []
    for (zone_id,) in db.query(HostZone.id).order_by(HostZone.id).all():
        account = (
            db.query(Account.uuid)
            .filter(Account.host_zone_id == zone_id)
            .order_by(Account.id)
            .first()
        )
        if not account:
            lines.append(f"zone={zone_id} no account")
            continue

        for name, params in options:
            try:
                body = sub(
                    account.uuid,
                    request=None,
                    plain=True,
                    info=False,
                    db=db,
                    **params,
                ).body
                body = body.replace(account.uuid.encode(), b"<uuid>")
                links = body.count(b"\n")
                digest = hashlib.sha256(body).hexdigest()
                answer = f"lines={links} sha256={digest}"
            except Exception as error:
                # only the class: the message can quote a link, name or address
                db.rollback()
                answer = f"error={type(error).__name__}"
            lines.append(f"zone={zone_id} option={name} {answer}")
    return lines


def _read(queries):
    from src.database import SessionLocal

    # read-only on PostgreSQL, in every transaction; SQLite ignores the option
    engine = SessionLocal.kw["bind"].execution_options(postgresql_readonly=True)
    db = SessionLocal(bind=engine)
    try:
        return fingerprint(db, queries)
    finally:
        db.rollback()
        db.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--q",
        action="append",
        default=[],
        metavar="TEXT",
        help="also hash the answer for ?q=TEXT (repeatable)",
    )
    args = parser.parse_args(argv)

    # errors and log lines can quote the database URL, so only a class gets out
    logging.disable(logging.CRITICAL)
    try:
        lines = _read(args.q)
    except Exception as error:
        sys.exit(f"Failed: {type(error).__name__}")
    finally:
        logging.disable(logging.NOTSET)

    for line in lines:
        print(line)
    if any(" error=" in line for line in lines):
        sys.exit("Some answers failed: do not compare, equal errors prove nothing.")
    if not any(" sha256=" in line for line in lines):
        sys.exit(
            "Nothing was hashed (no host zone with an account): "
            "is this the right database?"
        )


if __name__ == "__main__":
    main()
