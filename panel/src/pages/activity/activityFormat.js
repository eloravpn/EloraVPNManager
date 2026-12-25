import dayjs from 'dayjs';
import { periodParams } from 'pages/reports/periodUtils';

const DEFAULT_DAYS = 30;

/** Without dates: the last 30 days, or everything when a number is searched. */
export const usesDefaultPeriod = (filters) =>
  !['start_date', 'end_date', 'order_id', 'payment_id', 'account_id'].some((name) => filters[name]);

export const toQuery = (filters, now = dayjs()) => {
  const period = usesDefaultPeriod(filters)
    ? { start_date: now.subtract(DEFAULT_DAYS, 'day') }
    : filters;
  const query = { ...filters, ...periodParams(period) };
  return Object.fromEntries(Object.entries(query).filter(([, value]) => value));
};

export const actorText = ({ actor_type: type, actor_name: name }) => {
  if (type === 'customer') return 'Customer';
  if (type === 'admin') return name || 'Admin';
  return name ? `System (${name})` : 'System';
};

export const RESULTS = {
  ok: { name: 'Done' },
  refused: { name: 'Refused', color: 'warning' },
  failed: { name: 'Failed', color: 'error' }
};
