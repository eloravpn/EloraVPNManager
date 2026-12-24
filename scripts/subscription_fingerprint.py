"""Hash what the subscription link answers in each host zone.

Run it before and after a change to how links are built: equal lines mean the
links did not change. It only reads the database, and the output holds no link,
name or address.

    python scripts/subscription_fingerprint.py [--q TEXT ...]

Use the same --q texts in the same order both times: they are printed as numbers.
"""

import argparse
import hashlib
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

    from src.database import SessionLocal

    db = SessionLocal()
    try:
        lines = fingerprint(db, args.q)
    except Exception as error:
        sys.exit(f"Failed: {type(error).__name__}")
    finally:
        db.rollback()
        db.close()

    if not lines:
        sys.exit("No host zone: is this the right database?")
    print("\n".join(lines))
    if any(" error=" in line for line in lines):
        sys.exit("Some answers failed: do not compare, equal errors prove nothing.")


if __name__ == "__main__":
    main()
