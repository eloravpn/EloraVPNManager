// The same rules as the server: a button is shown only where it is accepted.
const isUnpaid = (order) => ['OPEN', 'PENDING'].includes(order?.status);

export const canEditOrder = isUnpaid;

// an order without a service is never delivered, so it cannot be paid
export const canPayOrder = (order) => isUnpaid(order) && Boolean(order.service_id);

export const canCompleteOrder = (order) => order?.status === 'PAID';

export const canRefundOrder = (order) =>
  order?.status === 'COMPLETED' &&
  (order.total || 0) - (order.total_discount_amount || 0) - (order.refunded_amount || 0) > 0;

/** What the customer pays, and what their balance (a debt counts too) does not cover. */
export const orderPrice = ({ total, total_discount_amount, extra_discount }, balance) => {
  const price = (+total || 0) - (+total_discount_amount || 0) - (+extra_discount || 0);
  return { price, missing: price > 0 ? Math.max(0, price - (balance || 0)) : 0 };
};

/** What picking a plan fills in: the server keeps an order as it was while its plan is the same. */
export const planValues = (service, order) => {
  const samePlan = Boolean(order?.id) && service.id === order.service_id;
  const { duration, data_limit, total, total_discount_amount } = samePlan
    ? order
    : { ...service, total: service.price, total_discount_amount: service.discount };
  return {
    duration: duration || 0,
    data_limit: data_limit || 0,
    total: total || 0,
    total_discount_amount: total_discount_amount || 0,
    extra_discount: 0,
    dis: 0
  };
};
