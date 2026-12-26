from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, constr, validator

from src.accounts.schemas import AccountResponse
from src.hosts.schemas import HostZoneResponse
from src.users.schemas import UserResponse
from src.utils.dates import naive_utc


class TransactionType(str, Enum):
    payment = "PAYMENT"
    order = "ORDER"
    bonus = "BONUS"
    adjustment = "ADJUSTMENT"


class PaymentMethod(str, Enum):
    money_order = "MONEY_ORDER"
    online = "ONLINE"
    cryptocurrencies = "CRYPTOCURRENCIES"


class PaymentStatus(str, Enum):
    pending = "PENDING"
    canceled = "CANCELED"
    paid = "PAID"


class OrderStatus(str, Enum):
    open = "OPEN"
    pending = "PENDING"
    canceled = "CANCELED"
    paid = "PAID"
    completed = "COMPLETED"


class TransactionBase(BaseModel):
    description: str
    user_id: Optional[int] = None
    payment_id: Optional[int] = None
    order_id: Optional[int] = None
    payment_account_id: Optional[int] = None
    amount: int
    type: TransactionType = TransactionType.payment

    @property
    def amount_readable(self):
        if self.amount:
            return f"{self.amount:,}"
        else:
            return 0


class TransactionCreate(TransactionBase):
    pass


class TransactionModify(TransactionBase):
    pass


# far above any real amount, far below what BIGINT holds
MAX_MANUAL_AMOUNT = 10**12

Reason = constr(strip_whitespace=True, min_length=3, max_length=300)


class ReasonRequest(BaseModel):
    reason: Reason


class ManualTransactionCreate(BaseModel):
    """A balance change booked by hand. Orders and payments have their own actions."""

    user_id: int
    type: TransactionType = TransactionType.adjustment
    amount: int = Field(..., ge=-MAX_MANUAL_AMOUNT, le=MAX_MANUAL_AMOUNT)
    reason: Reason
    # made once per form, so a second click or a retry is not booked again
    request_id: constr(strip_whitespace=True, min_length=8, max_length=64)

    @validator("type")
    def only_manual_types(cls, value):
        if value not in (TransactionType.adjustment, TransactionType.bonus):
            raise ValueError("Only ADJUSTMENT and BONUS can be added by hand")
        return value

    @validator("amount")
    def amount_moves_money(cls, value, values):
        if value == 0:
            raise ValueError("Amount cannot be zero")
        if value < 0 and values.get("type") == TransactionType.bonus:
            raise ValueError("A bonus must be above zero, use an adjustment")
        return value


class OrderRefund(ReasonRequest):
    amount: int = Field(..., gt=0, le=MAX_MANUAL_AMOUNT)
    request_id: constr(strip_whitespace=True, min_length=8, max_length=64)


class PaymentBase(BaseModel):
    user_id: Optional[int] = None
    order_id: Optional[int] = None
    payment_account_id: Optional[int] = None
    paid_at: Optional[datetime] = datetime.utcnow()
    verify: Optional[bool] = True
    total: int

    method: PaymentMethod = PaymentMethod.money_order
    status: PaymentStatus = PaymentStatus.pending

    _utc = validator("paid_at", allow_reuse=True)(naive_utc)


class PaymentCreate(PaymentBase):
    # a negative payment would debit past zero; responses stay lenient for old rows
    total: int = Field(..., ge=0)


class PaymentModify(PaymentBase):
    total: int = Field(..., ge=0)


class PaymentBase(PaymentBase):
    pass


class ServiceBase(BaseModel):
    host_zone_ids: Optional[List[int]] = None
    name: str
    duration: int = 1
    data_limit: int = 0
    ip_limit: Optional[int] = 0
    price: int = 0
    discount: int = 0
    enable: bool = True


class ServiceCreate(ServiceBase):
    pass


class ServiceModify(ServiceBase):
    pass


class ServiceResponse(ServiceBase):
    id: int
    host_zones: Optional[List[HostZoneResponse]]
    created_at: datetime
    modified_at: datetime

    def dict(cls, *args, **kwargs):
        return super().dict(*args, **kwargs)

    class Config:
        orm_mode = True


class ServicesResponse(BaseModel):
    services: List[ServiceResponse]
    total: int


class OrderBase(BaseModel):
    user_id: Optional[int] = None
    account_id: Optional[int] = None
    service_id: Optional[int] = None
    duration: Optional[int] = None
    data_limit: Optional[int] = None
    ip_limit: Optional[int] = 0
    total: Optional[int] = None
    total_discount_amount: Optional[int] = None

    status: OrderStatus = OrderStatus.open


class OrderCreate(OrderBase):
    extra_discount: int = Field(default=0, ge=0)
    discount_percent: float = Field(default=0, ge=0, le=100)  # after the others
    price: Optional[int] = None  # what the admin saw; a different price is refused
    is_debt: Optional[bool] = False
    pass


class OrderModify(OrderBase):
    """An unpaid order. With a service its price, days and data are not taken from here."""

    total_discount_amount: int = 0


class OrderPay(BaseModel):
    """Pay an unpaid order; an amount above 0 also records that payment."""

    price: int  # what the admin saw; a different price is refused
    amount: int = Field(default=0, ge=0, le=MAX_MANUAL_AMOUNT)
    payment_account_id: Optional[int] = None
    method: PaymentMethod = PaymentMethod.money_order
    paid_at: Optional[datetime] = None
    verify: bool = True
    is_debt: bool = False

    _utc = validator("paid_at", allow_reuse=True)(naive_utc)


class OrderComplete(BaseModel):
    account_id: int


class OrderResponse(OrderBase):
    id: int
    user: Optional[UserResponse]
    account: Optional[AccountResponse]
    service: Optional[ServiceResponse]
    canceled_by: Optional[str] = None
    cancel_reason: Optional[str] = None
    refunded_amount: int = 0
    created_at: datetime
    modified_at: datetime

    def dict(cls, *args, **kwargs):
        return super().dict(*args, **kwargs)

    class Config:
        orm_mode = True


class TransactionResponse(TransactionBase):
    id: int
    user: Optional[UserResponse]
    order: Optional[OrderResponse]
    service: Optional[ServiceResponse]
    created_by: Optional[str] = None
    reason: Optional[str] = None
    reverses_transaction_id: Optional[int] = None
    created_at: datetime
    modified_at: datetime

    def dict(cls, *args, **kwargs):
        return super().dict(*args, **kwargs)

    class Config:
        orm_mode = True


class PaymentResponse(PaymentBase):
    id: int
    user: Optional[UserResponse]
    order: Optional[OrderResponse]
    payment_account: Optional["PaymentAccountResponse"] = None
    # what the customer typed in the bot; `total` stays 0 until an admin approves it
    submitted_amount: Optional[int] = None
    verified_by: Optional[str] = None
    verified_at: Optional[datetime] = None
    # who approved or rejected a bot top-up; empty for older ones
    reviewed_by: Optional[str] = None
    # canceled after it was approved; reviewed_by is still who approved it
    reversed: bool = False
    created_at: datetime
    modified_at: datetime

    def dict(cls, *args, **kwargs):
        return super().dict(*args, **kwargs)

    class Config:
        orm_mode = True


class TransactionsResponse(BaseModel):
    transactions: List[TransactionResponse]
    total: int


class StatementRow(BaseModel):
    id: int
    created_at: Optional[datetime]
    type: TransactionType
    reason: str
    amount: int
    balance: int  # after this row
    created_by: Optional[str]
    order_id: Optional[int]
    payment_id: Optional[int]


class StatementResponse(BaseModel):
    user_id: int
    name: str
    opening: int
    rows: List[StatementRow]
    closing: int
    balance: int  # stored on the customer today
    difference: int  # that balance minus all transactions; not 0 for some old customers


class ReceivedRow(BaseModel):
    payment_account_id: Optional[int]
    bank_name: Optional[str]
    card_number: Optional[str]
    owner_name: Optional[str]
    owner_family: Optional[str]
    amount: int


class BalanceDifference(BaseModel):
    user_id: int
    balance: int
    transactions: int


class MoneyReportResponse(BaseModel):
    """received + sales + refunds + bonuses + adjustments = change."""

    received_by_account: List[ReceivedRow]
    received: int
    sales: int
    refunds: int
    bonuses: int
    adjustments: int
    opening: int
    change: int
    closing: int
    discounts: int  # not a transaction, so not a part of change
    # closing = customer_credit + customer_debt + without_customer
    customer_credit: int
    customer_debt: int
    without_customer: int  # rows left by customers deleted in older versions
    balance_differences: List[BalanceDifference]  # today, whatever the period


class AdjustmentRow(BaseModel):
    id: int
    amount: int
    reason: Optional[str]
    created_at: datetime


class CorrectionPreview(BaseModel):
    """What canceling an order or reversing a payment does to the balance."""

    change: int
    balance: int
    # already booked by hand: the admin must not give the same money back twice
    recent_adjustments: List[AdjustmentRow] = []


class PayPreview(BaseModel):
    price: int
    balance: int
    missing: int


class RefundPreview(CorrectionPreview):
    """`change` is the most that can be refunded."""

    account_email: Optional[str] = None
    turns_off: bool = False
    starts_order_id: Optional[int] = None  # the reserve that starts instead


class OrderListItem(OrderResponse):
    paid_amount: int  # charged and not given back


class OrdersResponse(BaseModel):
    orders: List[OrderListItem]
    total: int


class OrderDetailsPayment(BaseModel):
    id: int
    created_at: Optional[datetime]
    paid_at: Optional[datetime]
    total: Optional[int]
    status: PaymentStatus
    method: PaymentMethod
    bank_name: Optional[str]
    card_number: Optional[str]
    verified_by: Optional[str]


class OrderDetailsTransaction(BaseModel):
    id: int
    created_at: Optional[datetime]
    type: TransactionType
    reason: str
    amount: int
    created_by: Optional[str]
    payment_id: Optional[int]


class OrderDetailsCode(BaseModel):
    code: str
    amount: int
    created_at: Optional[datetime]
    returned_at: Optional[datetime]


class OrderDetailsResponse(BaseModel):
    order: OrderListItem
    payments: List[OrderDetailsPayment]
    transactions: List[OrderDetailsTransaction]
    code: Optional[OrderDetailsCode]


class PaymentsResponse(BaseModel):
    payments: List[PaymentResponse]
    total: int


class PaymentAccountBase(BaseModel):
    card_number: constr(min_length=16, max_length=16)
    account_number: constr(max_length=128)
    bank_name: Optional[str]
    shaba: Optional[str]
    owner_name: str
    owner_family: str
    enable: bool = True
    min_payment_for_bot: int = 0
    max_daily_transactions: int = 100
    max_daily_amount: int = 1000000000
    min_payment_amount: int = 0
    user_id: Optional[int] = None
    payment_notice: Optional[str] = None
    bonus_threshold: Optional[int] = Field(None, ge=0)
    bonus_percent: Optional[int] = Field(None, ge=0, le=100)


class PaymentAccountCreate(PaymentAccountBase):
    pass


class PaymentAccountModify(PaymentAccountBase):
    pass


class PaymentAccountResponse(PaymentAccountBase):
    id: int
    created_at: datetime
    modified_at: datetime

    class Config:
        orm_mode = True


class PaymentAccountsResponse(BaseModel):
    payment_accounts: List[PaymentAccountResponse]
    total: int


class PaymentVerifyUpdate(BaseModel):
    verify: bool


class PaymentWithOrderCreate(BaseModel):
    user_id: int
    payment_account_id: Optional[int] = None
    paid_at: Optional[datetime] = Field(default_factory=datetime.utcnow)
    verify: bool = True
    method: PaymentMethod = PaymentMethod.money_order
    status: PaymentStatus = PaymentStatus.paid
    discount_percent: float = Field(default=0, ge=0, le=100)

    # Order fields
    account_id: Optional[int] = None
    service_id: Optional[int] = None
    duration: Optional[int] = 1
    data_limit: Optional[int] = 0
    ip_limit: Optional[int] = 0
    total: Optional[int] = 0
    total_discount_amount: Optional[int] = 0
    extra_discount: int = Field(default=0, ge=0)
    order_status: OrderStatus = OrderStatus.paid
    price: Optional[int] = None  # what the admin saw; a different price is refused
    is_debt: bool = False

    _utc = validator("paid_at", allow_reuse=True)(naive_utc)


class PaymentWithOrderResponse(BaseModel):
    payment: PaymentResponse
    order: OrderResponse

    class Config:
        orm_mode = True


TransactionResponse.update_forward_refs()
PaymentResponse.update_forward_refs()
OrdersResponse.update_forward_refs()
PaymentWithOrderResponse.update_forward_refs()
