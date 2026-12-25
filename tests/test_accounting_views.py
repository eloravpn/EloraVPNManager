"""Statement, money report and the totals built on them: the figures always add up."""

import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
from sqlalchemy import func

import src.commerce.router as commerce_router
import src.commerce.service as commerce
import src.users.service as user_service
from src.commerce.models import Order, Payment, PaymentAccount, Transaction
from src.commerce.reports import get_money_report, get_statement
from src.commerce.schemas import (
    OrderPay,
    OrderStatus,
    PaymentCreate,
    PaymentModify,
    PaymentStatus,
    PaymentWithOrderCreate,
    TransactionType,
)
from src.discount.rules import purchase_stats
from src.users.models import User
from tests.test_admin_notification_handlers import admin_handlers
from tests.test_ledger_corrections import BOSS, LedgerCase
from tests.test_referral_unseed_migration import load

BONUS, ORDER = TransactionType.bonus, TransactionType.order
PAYMENT, ADJUSTMENT = TransactionType.payment, TransactionType.adjustment


def day(number, **time):
    return datetime(2026, 5, number, **time)


class MixedLedgerCase(LedgerCase):
    """Two customers, a deleted one, and everything that can happen to money."""

    def setUp(self):
        super().setUp()
        self.db.add(User(id=2, username="other", first_name="=Sara", balance=0))
        self.db.add(PaymentAccount(id=6, user_id=1, card_number="2"))
        self.db.add_all(
            Payment(id=id_, user_id=user_id, total=total, status=PaymentStatus.paid)
            for id_, user_id, total in ((1, 1, 500), (2, 2, 300), (3, 1, 70))
        )
        self.db.flush()
        self.db.get(Payment, 2).reviewed_by_admin_id = 777
        self.db.add_all(
            [
                self.sale(1, 200, 20, OrderStatus.completed),
                self.sale(2, 100, 0, OrderStatus.canceled),
                # free with a code: never charged, so no transaction
                self.sale(3, 90, 90, OrderStatus.completed),
                # nobody paid for this one
                self.sale(4, 5000, 40, OrderStatus.open),
                # discounted more than its price by an old version
                self.sale(5, 60, 65, OrderStatus.completed),
            ]
        )
        for id_, when, user_id, type_, amount, fields in (
            (1, None, 1, BONUS, 11, {}),  # an old row without a date
            (2, day(1), 1, PAYMENT, 500, dict(payment_id=1, payment_account_id=5)),
            (3, day(1), 1, BONUS, 50, dict(payment_id=1, payment_account_id=5)),
            (4, day(2), 1, ORDER, -180, dict(order_id=1)),
            (5, day(2), 1, ORDER, -100, dict(order_id=2)),
            (6, day(3), 1, ORDER, 100, dict(order_id=2)),  # canceled
            (7, day(4), 1, ORDER, 30, dict(order_id=1)),  # part refund
            (8, day(4), 2, PAYMENT, 300, dict(payment_id=2, payment_account_id=6)),
            (9, day(4), 1, PAYMENT, 70, dict(payment_id=3)),  # no bank account
            (10, day(5), 1, ADJUSTMENT, -500, dict(undo=2, payment_account_id=5)),
            (11, day(5), 1, ADJUSTMENT, -50, dict(undo=3, payment_account_id=5)),
            (12, day(6), 1, ADJUSTMENT, -9, dict(reason="typo", created_by="boss")),
            (13, day(6), 2, BONUS, -4, {}),  # a correction from before adjustments
            (14, day(6), None, PAYMENT, 25, {}),  # left by a deleted customer
        ):
            self.db.add(
                Transaction(
                    id=id_,
                    created_at=when or day(1),
                    user_id=user_id,
                    type=type_,
                    amount=amount,
                    description="<b>paid</b> &amp; done",
                    reverses_transaction_id=fields.pop("undo", None),
                    **fields,
                )
            )
        self.db.flush()
        # the column default fills an empty date, so it is emptied afterwards
        self.db.query(Transaction).filter_by(id=1).update({"created_at": None})
        for user_id in (1, 2):
            total = self.db.query(func.sum(Transaction.amount))
            self.db.get(User, user_id).balance = total.filter(
                Transaction.user_id == user_id
            ).scalar()
        self.db.commit()

    @staticmethod
    def sale(id_, total, discount, status):
        return Order(
            id=id_,
            user_id=1,
            total=total,
            total_discount_amount=discount,
            status=status,
            created_at=day(2),
        )


class MoneyReportTest(MixedLedgerCase):
    PERIODS = [
        (None, None),
        (None, day(3)),
        (day(1), day(5)),
        (day(5), day(6)),
        (day(6), None),
        (day(20), None),
    ]

    def test_every_transaction_is_in_exactly_one_line(self):
        for start, end in self.PERIODS:
            with self.subTest(start=start, end=end):
                report = get_money_report(self.db, start, end)
                before = get_money_report(self.db, None, start) if start else None
                self.assertEqual(report["opening"], before["change"] if before else 0)
                booked = sum(
                    row.amount
                    for row in self.db.query(Transaction)
                    if (start is None or (row.created_at or datetime.min) >= start)
                    and (end is None or (row.created_at or datetime.min) < end)
                )
                lines = ("received", "sales", "refunds", "bonuses", "adjustments")
                self.assertEqual(sum(report[line] for line in lines), booked)
                self.assertEqual(report["change"], booked)
                self.assertEqual(
                    sum(row["amount"] for row in report["received_by_account"]),
                    report["received"],
                )
                self.assertEqual(
                    report["closing"],
                    report["customer_credit"]
                    + report["customer_debt"]
                    + report["without_customer"],
                )

    def test_the_lines(self):
        report = get_money_report(self.db, day(1), day(5))
        accounts = {
            row["payment_account_id"]: row["amount"]
            for row in report["received_by_account"]
        }
        self.assertEqual(accounts, {5: 500, 6: 300, None: 70})
        self.assertEqual((report["sales"], report["refunds"]), (-280, 130))
        self.assertEqual((report["bonuses"], report["adjustments"]), (50, 0))
        self.assertEqual(report["discounts"], 20 + 90 + 60)
        self.assertEqual(report["opening"], 11)

    def test_a_reversal_leaves_the_line_it_undoes_on_its_own_day(self):
        report = get_money_report(self.db, day(5), day(6))
        self.assertEqual((report["received"], report["bonuses"]), (-500, -50))
        self.assertEqual(report["adjustments"], 0)
        self.assertEqual(report["discounts"], 0)

    def test_debt_is_counted_apart_from_credit(self):
        self.credit(-1000)
        report = get_money_report(self.db)
        self.assertEqual(report["customer_debt"], self.balance())
        self.assertEqual(report["customer_credit"], 296)
        self.assertEqual(report["without_customer"], 25)

    def test_the_route_lists_balances_that_do_not_match(self):
        self.db.query(User).filter_by(id=2).update({"balance": 1000})
        self.db.commit()
        report = commerce_router.get_money_report_of_period(None, None, self.db, BOSS)
        self.assertEqual(
            report["balance_differences"],
            [{"user_id": 2, "balance": 1000, "transactions": 296}],
        )
        self.assertEqual(report["customer_credit"], 296)

    def test_an_empty_database(self):
        self.db.query(Transaction).delete()
        self.db.query(Order).delete()
        self.db.commit()
        report = get_money_report(self.db)
        self.assertEqual(report.pop("received_by_account"), [])
        self.assertEqual(set(report.values()), {0})


class StatementTest(MixedLedgerCase):
    def test_opening_plus_movements_is_closing_for_every_customer(self):
        days = [None, day(2), day(4), day(5), None]
        for user in self.db.query(User):
            closing = 0
            for start, end in zip(days, days[1:]):
                statement = get_statement(self.db, user, start, end)
                self.assertEqual(statement["opening"], closing)
                closing += sum(row["amount"] for row in statement["rows"])
                self.assertEqual(statement["closing"], closing)
                if statement["rows"]:
                    self.assertEqual(statement["rows"][-1]["balance"], closing)
            self.assertEqual((closing, statement["difference"]), (user.balance, 0))

    def test_the_rows_say_why_and_who(self):
        rows = get_statement(self.db, self.user)["rows"]
        self.assertEqual([row["id"] for row in rows], [*range(1, 8), *range(9, 13)])
        self.assertEqual((rows[-1]["reason"], rows[-1]["created_by"]), ("typo", "boss"))
        self.assertEqual(
            (rows[0]["reason"], rows[0]["created_by"]), ("paid & done", None)
        )
        topup = get_statement(self.db, self.db.get(User, 2))["rows"][0]
        self.assertEqual(topup["created_by"], "Telegram 777")

    def test_an_old_difference_is_shown_and_not_fixed(self):
        self.db.query(User).filter_by(id=1).update({"balance": User.balance - 5})
        self.db.commit()
        statement = get_statement(self.db, self.user, day(5), day(6))
        self.assertEqual(statement["difference"], -5)
        self.assertEqual(statement["balance"], self.balance())

    def test_the_route(self):
        tehran = timezone(timedelta(hours=3, minutes=30))
        # 03:30 in Tehran is midnight UTC
        start, end = (day(n, hour=3, minute=30).replace(tzinfo=tehran) for n in (2, 3))
        statement = commerce_router.get_user_statement(1, start, end, self.db, BOSS)
        self.assertEqual([row["id"] for row in statement["rows"]], [4, 5])
        for route, args in (
            (commerce_router.get_user_statement, [1]),
            (commerce_router.get_money_report_of_period, []),
        ):
            with self.assertRaises(HTTPException) as caught:
                route(*args, end, start, self.db, BOSS)
            self.assertEqual(caught.exception.status_code, 400)
        for user_id in (0, 99):
            with self.assertRaises(HTTPException) as caught:
                commerce_router.get_user_statement(user_id, None, None, self.db, BOSS)
            self.assertEqual(caught.exception.status_code, 404)


class FilterTest(MixedLedgerCase):
    def ids(self, **where):
        rows, count = commerce.get_transactions(self.db, **where)
        self.assertEqual(len(rows), count)
        return sorted(row.id for row in rows)

    def test_by_order_payment_and_date(self):
        self.assertEqual(self.ids(order_id=1), [4, 7])
        # with what reversed it
        self.assertEqual(self.ids(payment_id=1), [2, 3, 10, 11])
        self.assertEqual(self.ids(start_date=day(2), end_date=day(4)), [4, 5, 6])

    def test_the_totals_of_the_bot_and_the_customer_list_leave_out_reversals(self):
        total = commerce.get_transactions_sum
        self.assertEqual(total(self.db, type_=PAYMENT), 300 + 70 + 25)
        self.assertEqual(total(self.db, type_=BONUS), 11 - 4)
        self.assertEqual(total(self.db, type_=ADJUSTMENT), -9)
        users = user_service.attach_user_stats(self.db, self.db.query(User).all())
        self.assertEqual({u.id: u.bonus_total for u in users}, {1: 11, 2: -4})

    def test_total_spent_is_the_same_everywhere(self):
        self.db.get(Order, 1).refunded_amount = 30
        self.db.commit()
        (user,) = user_service.attach_user_stats(self.db, [self.user])
        self.assertEqual(user.total_spent, 150)
        self.assertEqual(user.total_spent, purchase_stats(self.db, 1)[1])
        spent = user_service.UserSortingOptions["-spent"].value.element
        self.assertEqual(self.db.query(spent).filter(User.id == 1).scalar(), 150)
        self.assertEqual(user.orders_count, 4)


class PaymentRecordTest(LedgerCase):
    def payment(self, **fields):
        data = dict(user_id=1, total=100000, status=PaymentStatus.paid)
        return commerce.create_payment(
            self.db,
            self.user,
            PaymentCreate(**{**data, **fields}),
            db_payment_account=self.db.get(PaymentAccount, 5),
            admin="boss",
        )

    def booked_accounts(self):
        rows = self.db.query(Transaction).filter_by(type=PAYMENT)
        return [row.payment_account_id for row in rows]

    def test_every_way_to_pay_stores_the_bank_account_and_who_verified(self):
        bank = self.db.get(PaymentAccount, 5)
        payments = [self.payment()]
        pending = self.payment(status=PaymentStatus.pending, verify=False)
        self.assertIsNone(pending.verified_by)
        data = PaymentModify(
            total=100000,
            status=PaymentStatus.paid,
            verify=True,
            payment_account_id=5,
            paid_at=day(1),
        )
        payments.append(commerce.update_payment(self.db, pending, data, admin="boss"))
        data = PaymentWithOrderCreate(user_id=1, service_id=1)
        service = self.db.get(commerce.Service, 1)
        payments.append(
            commerce.create_payment_with_order(
                self.db, self.user, data, bank, db_service=service, admin="boss"
            )[0]
        )
        order = self.order(OrderStatus.open)
        data = OrderPay(price=100000, amount=100000)
        commerce.pay_order(self.db, order, data, bank, admin="boss")
        payments.append(self.db.query(Payment).filter_by(order_id=order.id).one())

        self.assertEqual(self.booked_accounts(), [5] * 4)
        for payment in payments:
            self.assertEqual((payment.verify, payment.verified_by), (True, "boss"))
            self.assertIsNotNone(payment.verified_at)

    def test_editing_or_canceling_does_not_verify(self):
        payment = self.payment(status=PaymentStatus.pending)
        payment.verified_by = payment.verified_at = None  # as the bot leaves it
        self.db.commit()
        for status in (PaymentStatus.pending, PaymentStatus.canceled):
            data = PaymentModify(total=5, status=status, verify=True, paid_at=day(1))
            commerce.update_payment(self.db, payment, data, admin="boss")
            self.assertIsNone(payment.verified_by)

    def test_a_manual_payment_keeps_who_decided_it(self):
        for status in (PaymentStatus.paid, PaymentStatus.canceled):
            payment = self.payment(status=PaymentStatus.pending)
            for new_status, admin, expected in (
                (PaymentStatus.pending, "ann", None),  # an edit decides nothing
                (status, "boss", "boss"),
            ):
                data = PaymentModify(
                    total=100, status=new_status, verify=True, paid_at=day(1)
                )
                commerce.update_payment(self.db, payment, data, admin=admin)
                self.assertEqual(payment.reviewed_by, expected)

    def test_an_old_copy_does_not_undo_what_another_admin_saved(self):
        payment = self.payment(verify=False, status=PaymentStatus.pending)
        with self.Session() as other:
            stale = other.get(Payment, payment.id)
            commerce.set_payment_verify(self.db, payment, True, "ann")
            payment.payment_account_id = None
            self.db.commit()
            commerce.set_payment_verify(other, stale, True, "bob")
            self.assertEqual(stale.verified_by, "ann")
            data = PaymentModify(
                total=9, status=PaymentStatus.paid, verify=True, paid_at=day(1)
            )
            commerce.update_payment(other, stale, data, admin="bob")
        self.assertEqual(self.booked_accounts(), [None])

    def test_a_topup_approved_in_the_panel_stores_who_verified(self):
        payment = self.payment(status=PaymentStatus.pending)
        payment.source, payment.submitted_amount = "BOT_TOPUP", 100
        payment.verified_by = payment.verified_at = None
        self.db.commit()
        data = PaymentModify(
            total=100, status=PaymentStatus.paid, verify=True, paid_at=day(1)
        )
        payment = commerce.update_payment(self.db, payment, data, admin="boss")
        self.assertEqual((payment.verify, payment.verified_by), (True, "boss"))
        self.assertEqual((payment.status, payment.total), (PaymentStatus.paid, 100))

    def test_verifying_again_keeps_the_first_name(self):
        payment = self.payment(verify=False)
        for verify, admin, expected in (
            (True, "ann", "ann"),
            (True, "bob", "ann"),
            (False, "bob", None),
            (True, "bob", "bob"),
        ):
            commerce.set_payment_verify(self.db, payment, verify, admin)
            self.assertEqual(payment.verified_by, expected)
            self.assertEqual(payment.verified_at is None, expected is None)

    def test_the_migration_fills_old_rows_from_their_payment(self):
        engine = sa.create_engine("sqlite://")
        with engine.begin() as conn:
            for statement in (
                "CREATE TABLE payment (id INTEGER, payment_account_id INTEGER)",
                'CREATE TABLE "transaction" '
                "(id INTEGER, payment_id INTEGER, payment_account_id INTEGER)",
                "INSERT INTO payment VALUES (1, 5), (2, NULL)",
                'INSERT INTO "transaction" VALUES '
                "(1, 1, NULL), (2, 1, 6), (3, 2, NULL), (4, NULL, NULL)",
            ):
                conn.execute(sa.text(statement))
            with Operations.context(MigrationContext.configure(conn)):
                load("*_add_accounting_views.py").upgrade()
            rows = conn.execute(
                sa.text('SELECT payment_account_id FROM "transaction" ORDER BY id')
            )
            self.assertEqual([row[0] for row in rows], [5, 6, None, None])


class BotReportTest(unittest.TestCase):
    def test_every_period_has_its_four_lines(self):
        sums = {PAYMENT: 7000, ORDER: -6000, BONUS: 0, ADJUSTMENT: -5000}
        call = SimpleNamespace(
            id=1, message=SimpleNamespace(chat=SimpleNamespace(id=1), message_id=7)
        )
        with (
            patch.object(
                admin_handlers.utils,
                "get_transaction_sum",
                side_effect=lambda days, type_: sums[type_] - days,
            ),
            patch.object(admin_handlers, "bot") as bot,
        ):
            admin_handlers.report_transaction(call)
        text = bot.edit_message_text.call_args.kwargs["text"]
        for days in (1, 7, 30, 0):
            for name, amount in (
                ("Payment", 7000),
                ("Order", -6000),
                ("Adjustment", -5000),
            ):
                self.assertIn(f"*{name} *: `{amount - days:,}` IRT", text)


if __name__ == "__main__":
    unittest.main()
