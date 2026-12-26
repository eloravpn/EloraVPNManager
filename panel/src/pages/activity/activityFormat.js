import { periodParams } from 'pages/reports/periodUtils';
import { convertByteToInt } from 'utils';
import { showMoment } from 'utils/moments';
import { today } from 'utils/tehranDays';

const DEFAULT_DAYS = 30;

/** Without dates: the last 30 days, or everything when a number is searched. */
export const usesDefaultPeriod = (filters) =>
  !['start_date', 'end_date', 'order_id', 'payment_id', 'account_id'].some((name) => filters[name]);

export const toQuery = (filters, now = today()) => {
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

/** A value of the details: dates in the admin's zone and calendar, traffic in GB. */
export const showValue = (name, value) => {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (['data_limit', 'ip_limit'].includes(name) && value === 0) return 'Unlimited';
  if (['data_limit', 'used_traffic'].includes(name))
    return `${convertByteToInt(value).toFixed(2)} GB`;
  if (Array.isArray(value)) return value.map((item) => showValue('', item)).join(', ') || '—';
  if (/^\d{4}-\d\d-\d\dT/.test(value)) return showMoment(value);
  return typeof value === 'object' ? JSON.stringify(value) : String(value);
};

export const RESULTS = {
  ok: { name: 'Done' },
  refused: { name: 'Refused', color: 'warning' },
  failed: { name: 'Failed', color: 'error' }
};
