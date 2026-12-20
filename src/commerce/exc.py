from src.exc import EloraApplicationError


class MaxOpenOrderError(EloraApplicationError, Exception):
    """Exception raised for users that have too many open orders

    Attributes:
        total -- Total open orders
        message -- explanation of the error
    """

    def __init__(self, total: int = 1):
        self.total = total
        self._message = f"There are {total} open orders right now"
        super().__init__(self.message)


class MaxPendingOrderError(EloraApplicationError, Exception):
    """Exception raised for users that have too many open orders

    Attributes:
        total -- Total pending orders
        message -- explanation of the error
    """

    def __init__(self, total: int = 1):
        self._message = f"There are {total} pending orders right now"
        super().__init__(self._message)


class OrderNotEditableError(EloraApplicationError, Exception):
    """Exception raised when order not editable

    Attributes:
        message -- explanation of the error
    """

    def __init__(self, total: int = 1):
        self._message = f"Order is not editable"
        super().__init__(self._message)


class OrderStatusConflictError(EloraApplicationError, Exception):
    """Exception raised when the new status is not valid

    Attributes:
        message -- explanation of the error
    """

    def __init__(self, total: int = 1):
        self._message = f"Could not set this status"
        super().__init__(self._message)


class NoEnoughBalanceError(EloraApplicationError, Exception):
    """Exception raised when user don't have enough balance to place paid order

    Attributes:
        total -- Total
        message -- explanation of the error
    """

    def __init__(self, total: int = 0):
        self._message = f"Not enough balance to place PAID order with total: {total}"
        super().__init__(self._message)


class PaymentProcessingError(EloraApplicationError, Exception):
    """Exception raised when a paid payment could not be credited

    Attributes:
        message -- explanation of the error
    """

    def __init__(self):
        self._message = (
            "Could not process the payment, check the balance before retrying"
        )
        super().__init__(self._message)


class PaymentPaidStatusError(EloraApplicationError, Exception):
    """Exception raised when a PAID payment modified

    Attributes:
        message -- explanation of the error
    """

    def __init__(self):
        self._message = f"Could not Modify PAID payment"
        super().__init__(self._message)


class AccountOwnershipError(EloraApplicationError, Exception):
    """Exception raised when an order is linked to another user's account"""

    def __init__(self):
        self._message = "This account does not belong to the order's user"
        super().__init__(self._message)


class ReserveAlreadyExistsError(EloraApplicationError, Exception):
    """The account already holds a paid order (its reserve)

    Attributes:
        order_id -- the existing reserve order
    """

    def __init__(self, order_id: int = 0):
        self.order_id = order_id
        self._message = "This account already has a reserved order"
        super().__init__(self._message)


class PriceChangedError(EloraApplicationError, Exception):
    """The price to pay is higher than the one the customer confirmed

    Attributes:
        payable -- what the order would cost now
    """

    def __init__(self, payable: int = 0):
        self.payable = payable
        self._message = f"The price changed, it is now {payable}"
        super().__init__(self._message)


class UserBannedError(EloraApplicationError, Exception):
    """A banned customer cannot place orders"""

    def __init__(self):
        self._message = "This user is banned and cannot place orders"
        super().__init__(self._message)


class ReserveNotFoundError(EloraApplicationError, Exception):
    """The order is not this customer's paid reserve of this account (any more)"""

    def __init__(self):
        self._message = "This reserve does not exist or is already canceled"
        super().__init__(self._message)


class ReserveStartingError(EloraApplicationError, Exception):
    """The account is off: its reserve may be starting, so it cannot be canceled"""

    def __init__(self):
        self._message = "The reserve is about to start"
        super().__init__(self._message)
