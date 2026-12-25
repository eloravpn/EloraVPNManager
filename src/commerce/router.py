from datetime import datetime
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import src.accounts.service as account_service
import src.commerce.service as commerce_service
import src.users.service as user_service
from src.admins import audit
from src.admins.router import client_address
from src.admins.schemas import Admin
from src.commerce.exc import OrderNeedsServiceError, PaymentNotReversibleError
from src.commerce.models import Order, PaymentAccount
from src.commerce.reports import (
    get_money_report,
    get_order_details,
    get_statement,
    reason_text,
    set_paid_amounts,
)
from src.commerce.schemas import (
    OrderResponse,
    OrderDetailsResponse,
    OrderCreate,
    OrderComplete,
    OrderModify,
    OrderPay,
    OrderRefund,
    PayPreview,
    RefundPreview,
    OrdersResponse,
    OrderStatus,
    ServicesResponse,
    ServiceResponse,
    ServiceCreate,
    ServiceModify,
    PaymentResponse,
    PaymentCreate,
    PaymentModify,
    PaymentVerifyUpdate,
    PaymentWithOrderCreate,
    PaymentWithOrderResponse,
    PaymentsResponse,
    PaymentStatus,
    PaymentMethod,
    TransactionResponse,
    ManualTransactionCreate,
    ReasonRequest,
    CorrectionPreview,
    TransactionsResponse,
    TransactionType,
    StatementResponse,
    MoneyReportResponse,
    PaymentAccountResponse,
    PaymentAccountModify,
    PaymentAccountsResponse,
    PaymentAccountCreate,
)
from src.database import get_db
from src.exc import EloraApplicationError
from src.utils.dates import naive_utc

order_router = APIRouter()
service_router = APIRouter()
payment_router = APIRouter()
transaction_router = APIRouter()
payment_account_router = APIRouter()

from src.logger import logger


# Order Routes


@order_router.post("/orders/", tags=["Order"], response_model=OrderResponse)
def add_order(
    order: OrderCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_user = user_service.get_user(db, order.user_id)

    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    db_service = None
    db_account = None

    if order.account_id and order.account_id != 0:
        db_account = account_service.get_account(db=db, account_id=order.account_id)

        if not db_account:
            raise HTTPException(status_code=404, detail="Account not found")

    if order.service_id and order.service_id > 0:
        db_service = commerce_service.get_service(db=db, service_id=order.service_id)

        if not db_service:
            raise HTTPException(status_code=404, detail="Service not found")

    try:
        db_order = commerce_service.create_order(
            db=db,
            db_user=db_user,
            db_service=db_service if db_service else None,
            db_account=db_account if db_account else None,
            order=order,
            admin=admin.username,
        )
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Order already exists")
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())

    return db_order


@order_router.put("/orders/{order_id}", tags=["Order"], response_model=OrderResponse)
def modify_order(
    order_id: int,
    order: OrderModify,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
    ip: str = Depends(client_address),
):
    db_order = commerce_service.get_order(db, order_id=order_id)

    if not db_order:
        raise HTTPException(status_code=404, detail="Order not found")

    db_service = None
    if order.service_id and order.service_id > 0:
        db_service = commerce_service.get_service(db=db, service_id=order.service_id)
        if not db_service:
            raise HTTPException(status_code=404, detail="Service not found")
    if order.account_id and not account_service.get_account(db, order.account_id):
        raise HTTPException(status_code=404, detail="Account not found")

    try:
        return commerce_service.update_order(
            db=db,
            db_order=db_order,
            modify=order,
            db_service=db_service,
            actor_id=admin.id,
            ip=ip,
        )
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())


@order_router.get(
    "/orders/{order_id}/pay-preview", tags=["Order"], response_model=PayPreview
)
def preview_pay_order(
    order_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_order = commerce_service.get_order(db, order_id=order_id)
    if not db_order or not db_order.user:
        raise HTTPException(status_code=404, detail="Order not found")
    if db_order.status not in commerce_service.UNPAID:
        raise HTTPException(status_code=409, detail="This order is not waiting for pay")
    if not db_order.service_id:
        raise HTTPException(status_code=409, detail=OrderNeedsServiceError().message())

    price = commerce_service.order_price(db_order)
    balance = db_order.user.balance or 0
    # a debt counts too, but a free order needs no money even from a customer in debt
    missing = max(0, price - balance) if price else 0
    return {"price": price, "balance": balance, "missing": missing}


@order_router.post(
    "/orders/{order_id}/pay", tags=["Order"], response_model=OrderResponse
)
def pay_order(
    order_id: int,
    payload: OrderPay,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    """Take payment for an unpaid order: payment, charge and status together."""
    db_order = commerce_service.get_order(db, order_id=order_id)
    if not db_order:
        raise HTTPException(status_code=404, detail="Order not found")

    db_payment_account = None
    if payload.payment_account_id:
        db_payment_account = commerce_service.get_payment_account(
            db, payload.payment_account_id
        )
        if not db_payment_account:
            raise HTTPException(status_code=404, detail="Payment account not found")

    try:
        return commerce_service.pay_order(
            db=db,
            db_order=db_order,
            data=payload,
            db_payment_account=db_payment_account,
            admin=admin.username,
        )
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())


@order_router.post(
    "/orders/{order_id}/complete", tags=["Order"], response_model=OrderResponse
)
def complete_order(
    order_id: int,
    payload: OrderComplete,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    """Mark a paid order as delivered by hand, with the account that was given."""
    db_order = commerce_service.get_order(db, order_id=order_id)
    if not db_order:
        raise HTTPException(status_code=404, detail="Order not found")
    db_account = account_service.get_account(db, payload.account_id)
    if not db_account:
        raise HTTPException(status_code=404, detail="Account not found")

    try:
        return commerce_service.complete_order(
            db=db,
            db_order=db_order,
            db_account=db_account,
            by_hand=True,
            admin=admin.username,
        )
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())


@order_router.get(
    "/orders/{order_id}/refund-preview", tags=["Order"], response_model=RefundPreview
)
def preview_refund_order(
    order_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_order = commerce_service.get_order(db, order_id=order_id)
    if not db_order or not db_order.user:
        raise HTTPException(status_code=404, detail="Order not found")
    limit = commerce_service.get_order_refund(db, db_order)
    if db_order.status != OrderStatus.completed or limit <= 0:
        raise HTTPException(
            status_code=409, detail="Nothing can be refunded for this order"
        )

    effect = commerce_service.get_refund_effect(db, db_order)
    return {
        **_correction_preview(db, db_order.user, limit),
        "account_email": effect.account.email if effect.account else None,
        "turns_off": effect.turns_off,
        "starts_order_id": effect.reserve.id if effect.reserve else None,
    }


@order_router.post(
    "/orders/{order_id}/refund", tags=["Order"], response_model=OrderResponse
)
def refund_order(
    order_id: int,
    payload: OrderRefund,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    """Give back a delivered order, in full or in part. Its service is turned off."""
    db_order = commerce_service.get_order(db, order_id=order_id)
    if not db_order:
        raise HTTPException(status_code=404, detail="Order not found")

    try:
        return commerce_service.refund_order(
            db=db, db_order=db_order, data=payload, admin=admin.username
        )
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())


@order_router.post(
    "/orders/{order_id}/cancel", tags=["Order"], response_model=OrderResponse
)
def cancel_order(
    order_id: int,
    payload: ReasonRequest,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    """Cancel an undelivered order and give back what it charged."""
    db_order = commerce_service.get_order(db, order_id=order_id)

    if not db_order:
        raise HTTPException(status_code=404, detail="Order not found")

    try:
        return commerce_service.cancel_order(
            db=db, db_order=db_order, admin=admin.username, reason=payload.reason
        )
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())


@order_router.get(
    "/orders/{order_id}/cancel-preview",
    tags=["Order"],
    response_model=CorrectionPreview,
)
def preview_cancel_order(
    order_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_order = commerce_service.get_order(db, order_id=order_id)
    if not db_order:
        raise HTTPException(status_code=404, detail="Order not found")

    if db_order.status not in commerce_service.CANCELABLE:
        raise HTTPException(
            status_code=409, detail="This order can no longer be canceled"
        )

    return _correction_preview(
        db, db_order.user, commerce_service.get_order_refund(db, db_order)
    )


def _correction_preview(db: Session, db_user, change: int) -> dict:
    if db_user is None:  # deleted by an older version
        return {"change": 0, "balance": 0}
    return {
        "change": change,
        "balance": db_user.balance or 0,
        "recent_adjustments": [
            {
                "id": row.id,
                "amount": row.amount,
                "reason": reason_text(row),
                "created_at": row.created_at,
            }
            for row in commerce_service.get_recent_adjustments(db, db_user.id)
        ],
    }


@order_router.get("/orders/{order_id}", tags=["Order"], response_model=OrderResponse)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_order = commerce_service.get_order(db, order_id)
    if not db_order:
        raise HTTPException(status_code=404, detail="Order not found")

    return db_order


@order_router.get(
    "/orders/{order_id}/details", tags=["Order"], response_model=OrderDetailsResponse
)
def get_details_of_order(
    order_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    """The order with its payments, transactions and discount code."""
    db_order = commerce_service.get_order(db, order_id)
    if not db_order:
        raise HTTPException(status_code=404, detail="Order not found")

    return get_order_details(db, db_order)


@order_router.get("/orders/", tags=["Order"], response_model=OrdersResponse)
def get_orders(
    offset: int = None,
    limit: int = None,
    sort: str = None,
    status: OrderStatus = None,
    account_id: int = 0,
    user_id: int = 0,
    q: str = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    if sort is not None:
        opts = sort.strip(",").split(",")
        sort = []
        for opt in opts:
            try:
                sort.append(commerce_service.OrderSortingOptions[opt])
            except KeyError:
                raise HTTPException(
                    status_code=400, detail=f'"{opt}" is not a valid sort option'
                )

    orders, count = commerce_service.get_orders(
        db=db,
        offset=offset,
        limit=limit,
        sort=sort,
        status=status,
        account_id=account_id,
        user_id=user_id,
        q=q and q.strip(),
    )
    set_paid_amounts(db, orders)

    return {"orders": orders, "total": count}


# Service Routes


@service_router.post("/services/", tags=["Service"], response_model=ServiceResponse)
def add_service(
    service: ServiceCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    try:
        db_service = commerce_service.create_service(db=db, service=service)
    except IntegrityError as error:
        logger.error(error)
        raise HTTPException(status_code=409, detail="Service already exists")

    return db_service


@service_router.put(
    "/services/{service_id}", tags=["Service"], response_model=ServiceResponse
)
def modify_service(
    service_id: int,
    service: ServiceModify,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_service = commerce_service.get_service(db, service_id=service_id)
    if not db_service:
        raise HTTPException(status_code=404, detail="Service not found")

    return commerce_service.update_service(db=db, db_service=db_service, modify=service)


@service_router.get(
    "/services/{service_id}", tags=["Service"], response_model=ServiceResponse
)
def get_service(
    service_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_service = commerce_service.get_service(db, service_id)
    if not db_service:
        raise HTTPException(status_code=404, detail="Service not found")

    return db_service


@service_router.delete("/services/{service_id}", tags=["Service"])
def delete_service(
    service_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_service = commerce_service.get_service(db, service_id)
    if not db_service:
        raise HTTPException(status_code=404, detail="Service not found")

    try:
        commerce_service.remove_service(db=db, db_service=db_service)
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())
    return {}


@service_router.get("/services/", tags=["Service"], response_model=ServicesResponse)
def get_services(
    offset: int = None,
    limit: int = None,
    sort: str = None,
    q: str = None,
    enable: int = 1,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    if sort is not None:
        opts = sort.strip(",").split(",")
        sort = []
        for opt in opts:
            try:
                sort.append(commerce_service.ServiceSortingOptions[opt])
            except KeyError:
                raise HTTPException(
                    status_code=400, detail=f'"{opt}" is not a valid sort option'
                )

    services, count = commerce_service.get_services(
        db=db, offset=offset, limit=limit, sort=sort, q=q, enable=enable
    )

    return {"services": services, "total": count}


# Payment Routes


@payment_router.post("/payments/", tags=["Payment"], response_model=PaymentResponse)
def add_payment(
    payment: PaymentCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_user = user_service.get_user(db, payment.user_id)

    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    db_order: Order = None
    db_payment_account: PaymentAccount = None

    if payment.order_id and payment.order_id > 0:
        db_order = commerce_service.get_order(db=db, order_id=payment.order_id)

        if not db_order:
            raise HTTPException(status_code=404, detail="Order not found")

        if db_order.user_id != db_user.id:
            raise HTTPException(
                status_code=409, detail="This order does not belong to the user"
            )

    if payment.payment_account_id and payment.payment_account_id > 0:
        db_payment_account = commerce_service.get_payment_account(
            db, payment.payment_account_id
        )

        if not db_payment_account:
            raise HTTPException(status_code=404, detail="Payment account not found")

    try:
        db_payment = commerce_service.create_payment(
            db=db,
            db_user=db_user,
            db_payment_account=db_payment_account,
            db_order=db_order if db_order else None,
            payment=payment,
            admin=admin.username,
        )
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Payment already exists")
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())

    return db_payment


@payment_router.post(
    "/payments/with-order",
    tags=["Payment"],
    response_model=PaymentWithOrderResponse,
)
def add_payment_with_order(
    payload: PaymentWithOrderCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_user = user_service.get_user(db, payload.user_id)
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    db_payment_account: PaymentAccount = None
    if payload.payment_account_id and payload.payment_account_id > 0:
        db_payment_account = commerce_service.get_payment_account(
            db, payload.payment_account_id
        )
        if not db_payment_account:
            raise HTTPException(status_code=404, detail="Payment account not found")

    db_account = None
    if payload.account_id and payload.account_id > 0:
        db_account = account_service.get_account(db=db, account_id=payload.account_id)
        if not db_account:
            raise HTTPException(status_code=404, detail="Account not found")

    db_service = None
    if payload.service_id and payload.service_id > 0:
        db_service = commerce_service.get_service(db=db, service_id=payload.service_id)
        if not db_service:
            raise HTTPException(status_code=404, detail="Service not found")

    try:
        db_payment, db_order = commerce_service.create_payment_with_order(
            db=db,
            db_user=db_user,
            payload=payload,
            db_payment_account=db_payment_account,
            db_account=db_account,
            db_service=db_service,
            admin=admin.username,
        )
    except IntegrityError as error:
        logger.error(error)
        raise HTTPException(status_code=409, detail="Payment or order conflict")
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())

    return {"payment": db_payment, "order": db_order}


@payment_router.put(
    "/payments/{payment_id}", tags=["Payment"], response_model=PaymentResponse
)
def modify_payment(
    payment_id: int,
    payment: PaymentModify,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_payment = commerce_service.get_payment(db, payment_id=payment_id)
    if not db_payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    if payment.payment_account_id and payment.payment_account_id > 0:
        if not commerce_service.get_payment_account(db, payment.payment_account_id):
            raise HTTPException(status_code=404, detail="Payment account not found")

    try:
        db_payment = commerce_service.update_payment(
            db=db, db_payment=db_payment, modify=payment, admin=admin.username
        )
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Error on update payment")

    return db_payment


@payment_router.patch(
    "/payments/{payment_id}/verify", tags=["Payment"], response_model=PaymentResponse
)
def verify_payment(
    payment_id: int,
    payload: PaymentVerifyUpdate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_payment = commerce_service.get_payment(db, payment_id=payment_id)
    if not db_payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    return commerce_service.set_payment_verify(
        db=db, db_payment=db_payment, verify=payload.verify, admin=admin.username
    )


@payment_router.post(
    "/payments/{payment_id}/reverse", tags=["Payment"], response_model=PaymentResponse
)
def reverse_payment(
    payment_id: int,
    payload: ReasonRequest,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    """Undo a paid payment: its credit and its bonus leave the balance."""
    db_payment = commerce_service.get_payment(db, payment_id=payment_id)
    if not db_payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    try:
        return commerce_service.reverse_payment(
            db=db, db_payment=db_payment, admin=admin.username, reason=payload.reason
        )
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())


@payment_router.get(
    "/payments/{payment_id}/reverse-preview",
    tags=["Payment"],
    response_model=CorrectionPreview,
)
def preview_reverse_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_payment = commerce_service.get_payment(db, payment_id=payment_id)
    if not db_payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    if db_payment.status != PaymentStatus.paid:
        raise HTTPException(
            status_code=409, detail=PaymentNotReversibleError().message()
        )

    return _correction_preview(
        db, db_payment.user, -commerce_service.get_payment_reversal(db, db_payment)
    )


@payment_router.get(
    "/payments/{payment_id}", tags=["Payment"], response_model=PaymentResponse
)
def get_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_payment = commerce_service.get_payment(db, payment_id)
    if not db_payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    return db_payment


@payment_router.get("/payments/", tags=["Payment"], response_model=PaymentsResponse)
def get_payments(
    offset: int = None,
    limit: int = None,
    sort: str = None,
    status: PaymentStatus = None,
    method: PaymentMethod = None,
    verify: Optional[bool] = None,
    payment_account_id: int = 0,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    user_id: int = 0,
    q: str = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    if sort is not None:
        opts = sort.strip(",").split(",")
        sort = []
        for opt in opts:
            try:
                sort.append(commerce_service.PaymentSortingOptions[opt])
            except KeyError:
                raise HTTPException(
                    status_code=400, detail=f'"{opt}" is not a valid sort option'
                )

    payments, count = commerce_service.get_payments(
        db=db,
        offset=offset,
        limit=limit,
        sort=sort,
        status=status,
        method=method,
        verify=verify,
        payment_account_id=payment_account_id,
        start_date=naive_utc(start_date),
        end_date=naive_utc(end_date),
        user_id=user_id,
        q=q,
    )

    return {"payments": payments, "total": count}


# Transaction Routes


@transaction_router.post(
    "/transactions/", tags=["Transaction"], response_model=TransactionResponse
)
def add_transaction(
    transaction: ManualTransactionCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    """A bonus or an adjustment. Orders and payments write their own rows."""
    db_user = user_service.get_user(db, transaction.user_id)

    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    try:
        return commerce_service.add_manual_transaction(
            db=db, db_user=db_user, data=transaction, admin=admin.username
        )
    except EloraApplicationError as error:
        raise HTTPException(status_code=409, detail=error.message())


@transaction_router.get(
    "/transactions/{transaction_id}",
    tags=["Transaction"],
    response_model=TransactionResponse,
)
def get_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_transaction = commerce_service.get_transaction(db, transaction_id)
    if not db_transaction:
        raise HTTPException(status_code=404, detail="Transaction not found")

    return db_transaction


@transaction_router.get(
    "/transactions/", tags=["Transaction"], response_model=TransactionsResponse
)
def get_transactions(
    offset: int = None,
    limit: int = None,
    sort: str = None,
    type_: TransactionType = None,
    user_id: int = 0,
    order_id: int = 0,
    payment_id: int = 0,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    q: str = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    if sort is not None:
        opts = sort.strip(",").split(",")
        sort = []
        for opt in opts:
            try:
                sort.append(commerce_service.TransactionSortingOptions[opt])
            except KeyError:
                raise HTTPException(
                    status_code=400, detail=f'"{opt}" is not a valid sort option'
                )

    transactions, count = commerce_service.get_transactions(
        db=db,
        offset=offset,
        limit=limit,
        sort=sort,
        type_=type_,
        user_id=user_id,
        order_id=order_id,
        payment_id=payment_id,
        start_date=naive_utc(start_date),
        end_date=naive_utc(end_date),
        q=q,
    )

    return {"transactions": transactions, "total": count}


def _report_period(start_date: Optional[datetime], end_date: Optional[datetime]):
    start, end = naive_utc(start_date), naive_utc(end_date)
    if start and end and start > end:
        raise HTTPException(status_code=400, detail="The start is after the end")
    return start, end


@transaction_router.get(
    "/users/{user_id}/statement",
    tags=["Transaction"],
    response_model=StatementResponse,
)
def get_user_statement(
    user_id: int,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    """The customer's transactions from start_date up to, not including, end_date."""
    db_user = user_service.get_user(db, user_id)
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    return get_statement(db, db_user, *_report_period(start_date, end_date))


@transaction_router.get(
    "/reports/money", tags=["Transaction"], response_model=MoneyReportResponse
)
def get_money_report_of_period(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    """Every transaction from start_date up to, not including, end_date."""
    report = get_money_report(db, *_report_period(start_date, end_date))
    report["balance_differences"] = [
        {"user_id": user_id, "balance": balance, "transactions": total}
        for user_id, balance, total in commerce_service.get_balance_differences(db)
    ]
    return report


def _account_numbers(account) -> dict:
    """What customers pay to."""
    return {
        "card_number": account.card_number,
        "account_number": account.account_number,
    }


@payment_account_router.post(
    "/payment-accounts/", tags=["PaymentAccount"], response_model=PaymentAccountResponse
)
def add_payment_account(
    payment_account: PaymentAccountCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
    ip: str = Depends(client_address),
):
    db_user = user_service.get_user(db, payment_account.user_id)

    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    audit.record(
        db,
        "payment_account_created",
        actor_id=admin.id,
        details=audit.differences({}, _account_numbers(payment_account)),
        ip=ip,
    )
    try:
        db_account = commerce_service.create_payment_account(
            db=db, account=payment_account, db_user=db_user
        )
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Payment account already exists")

    return db_account


@payment_account_router.put(
    "/payment-accounts/{account_id}",
    tags=["PaymentAccount"],
    response_model=PaymentAccountResponse,
)
def modify_payment_account(
    account_id: int,
    account: PaymentAccountModify,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
    ip: str = Depends(client_address),
):
    db_account = commerce_service.get_payment_account(db, account_id=account_id)
    if not db_account:
        raise HTTPException(status_code=404, detail="Payment account not found")

    fields = account.dict(exclude_unset=True)
    changes = audit.differences(
        {name: getattr(db_account, name) for name in fields}, fields
    )
    if changes:
        audit.record(
            db,
            "payment_account_edited",
            actor_id=admin.id,
            details={"payment_account_id": account_id, **changes},
            ip=ip,
        )
    return commerce_service.update_payment_account(
        db=db, db_account=db_account, modify=account
    )


@payment_account_router.get(
    "/payment-accounts/{account_id}",
    tags=["PaymentAccount"],
    response_model=PaymentAccountResponse,
)
def get_payment_account(
    account_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    db_account = commerce_service.get_payment_account(db, account_id)
    if not db_account:
        raise HTTPException(status_code=404, detail="Payment account not found")

    return db_account


@payment_account_router.delete(
    "/payment-accounts/{account_id}", tags=["PaymentAccount"]
)
def delete_payment_account(
    account_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_owner),
    ip: str = Depends(client_address),
):
    db_account = commerce_service.get_payment_account(db, account_id)
    if not db_account:
        raise HTTPException(status_code=404, detail="Payment account not found")

    numbers = _account_numbers(db_account)
    audit.record(
        db,
        "payment_account_deleted",
        actor_id=admin.id,
        details={
            "payment_account_id": account_id,
            **audit.differences(numbers, dict.fromkeys(numbers)),
        },
        ip=ip,
    )
    try:
        commerce_service.remove_payment_account(db=db, db_account=db_account)
    except EloraApplicationError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=error.message())
    return {}


@payment_account_router.get(
    "/payment-accounts/",
    tags=["PaymentAccount"],
    response_model=PaymentAccountsResponse,
)
def get_payment_accounts(
    offset: int = None,
    limit: int = None,
    user_id: int = 0,
    enable: bool = None,
    q: str = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(Admin.get_current),
):
    accounts, count = commerce_service.get_payment_accounts(
        db=db, offset=offset, limit=limit, user_id=user_id, enable=enable, q=q
    )

    return {"payment_accounts": accounts, "total": count}
