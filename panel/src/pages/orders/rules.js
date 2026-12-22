import api from 'components/httpService/api';
import { calculateDiscounts } from 'pages/payments/add_edit/discountUtils';
import { convertToByte } from 'utils';

// The same rules as the server: a button is shown only where it is accepted.
const isUnpaid = (order) => ['OPEN', 'PENDING'].includes(order?.status);

export const canEditOrder = isUnpaid;

// an order without a service is never delivered, so it cannot be paid
export const canPayOrder = (order) => isUnpaid(order) && Boolean(order.service_id);

export const canCompleteOrder = (order) => order?.status === 'PAID';

export const canRefundOrder = (order) =>
  order?.status === 'COMPLETED' &&
  (order.total || 0) - (order.total_discount_amount || 0) - (order.refunded_amount || 0) > 0;

/** The price of an order in the form, step by step. */
export const priceOf = ({ total, total_discount_amount, extra_discount, discount_percent }) =>
  calculateDiscounts({
    grossTotal: total,
    serviceDiscount: Math.min(+total_discount_amount || 0, +total || 0),
    fixedDiscount: extra_discount,
    discountPercent: discount_percent
  });

const paysNow = (values) => Boolean(values.with_payment) && values.payment_status === 'PAID';

/** What the customer pays, and what their balance (a debt counts too) does not cover. */
export const orderPrice = (values, balance) => {
  const price = priceOf(values).finalPayable;
  const available = (balance || 0) + (paysNow(values) ? price : 0);
  return { price, missing: price > 0 ? Math.max(0, price - available) : 0 };
};

/** The discount that brings the price down to the balance; none helps when the price is paid now. */
export const discountToBalance = (values, balance, isEdit) => {
  if (paysNow(values)) return null;
  const covered = Math.max(0, balance || 0);
  if (isEdit) return { total_discount_amount: (+values.total || 0) - covered };
  const { grossTotal, serviceDiscount } = priceOf(values);
  return { extra_discount: grossTotal - serviceDiscount - covered, discount_percent: 0 };
};

/** Where a new order goes and with what: the price fields are the same with and without a payment. */
export const orderRequest = (values, balance) => {
  const { price, missing } = orderPrice(values, balance);
  const number = (name) => Number(values[name]) || 0;
  const order = {
    user_id: values.user_id,
    account_id: values.account_id || null,
    service_id: values.service_id || null,
    duration: number('duration'),
    // a service keeps its size in bytes; only a typed size is in GB
    data_limit: values.service_id ? number('data_limit') : convertToByte(number('data_limit')),
    ip_limit: number('ip_limit'),
    total: number('total'),
    total_discount_amount: number('total_discount_amount'),
    extra_discount: number('extra_discount'),
    discount_percent: number('discount_percent'),
    price,
    // a tick whose question is no longer shown does not count
    is_debt: Boolean(values.is_debt) && missing > 0
  };
  // a free order has no payment to record
  if (!values.with_payment || !price) return [api.orders, { ...order, status: values.status }];
  return [
    api.paymentWithOrder,
    {
      ...order,
      order_status: values.status,
      status: values.payment_status,
      payment_account_id: values.payment_account_id || null,
      method: values.method,
      paid_at: values.paid_at,
      verify: Boolean(values.verify)
    }
  ];
};

/** What picking a plan fills in: the server keeps an order as it was while its plan is the same. */
export const planValues = (service, order) => {
  const samePlan = Boolean(order?.id) && service.id === order.service_id;
  const { duration, data_limit, total, total_discount_amount } = samePlan
    ? order
    : {
        ...service,
        total: service.price,
        // a plan discounted below zero is free
        total_discount_amount: Math.min(service.discount, service.price)
      };
  return {
    duration: duration || 0,
    data_limit: data_limit || 0,
    total: total || 0,
    total_discount_amount: total_discount_amount || 0,
    extra_discount: 0,
    discount_percent: 0
  };
};
