import { parseServerTime } from 'utils';

export const isAccountActive = (account, now = new Date()) => {
  if (!account || !account.enable) return false;

  if (account.expired_at) {
    const expiry = parseServerTime(account.expired_at);
    if (expiry.isValid() && !expiry.isAfter(now)) {
      return false;
    }
  }

  const limit = Number(account.data_limit) || 0;
  const used = Number(account.used_traffic) || 0;
  if (limit > 0 && used >= limit) {
    return false;
  }

  return true;
};

export const getOrderNetAmount = (order) => {
  if (!order) return 0;
  const total = Number(order.total) || 0;
  const discount = Number(order.total_discount_amount) || 0;
  const refunded = Number(order.refunded_amount) || 0;
  return Math.max(0, total - discount - refunded);
};

export const summarizeCustomerContext = ({
  user = null,
  orders = [],
  balance = 0,
  now = new Date()
} = {}) => {
  const safeOrders = Array.isArray(orders) ? orders : [];
  const accounts = Array.isArray(user?.accounts) ? user.accounts : [];

  const totalAccounts = accounts.length;
  const activeAccounts = accounts.filter((acc) => isAccountActive(acc, now)).length;

  const nonCanceledOrders = safeOrders.filter((order) => order?.status !== 'CANCELED');
  // same rule as spent_amount() on the server: nothing counts until it is paid for
  const purchases = safeOrders.filter(
    (order) => ['PAID', 'COMPLETED'].includes(order?.status) && getOrderNetAmount(order) > 0
  );
  const totalSpent = purchases.reduce((sum, order) => sum + getOrderNetAmount(order), 0);

  const sortedPurchases = [...purchases].sort((a, b) => {
    const aTime = new Date(a?.modified_at || a?.created_at || 0).getTime();
    const bTime = new Date(b?.modified_at || b?.created_at || 0).getTime();
    return bTime - aTime;
  });

  const latest = sortedPurchases[0] || null;
  const lastPurchase = latest
    ? {
        id: latest.id,
        serviceName: latest?.service?.name || 'Custom Order',
        netAmount: getOrderNetAmount(latest),
        date: latest.modified_at || latest.created_at || null,
        status: latest.status
      }
    : null;

  const currentBalance =
    user && user.balance !== undefined && user.balance !== null
      ? Number(user.balance)
      : Number(balance) || 0;

  return {
    totalAccounts,
    activeAccounts,
    totalOrders: safeOrders.length,
    validOrdersCount: nonCanceledOrders.length,
    totalSpent,
    lastPurchase,
    currentBalance
  };
};
