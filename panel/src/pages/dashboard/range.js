import dayjs from 'dayjs';
import { endOfDay, startOfDay, today } from 'utils/tehranDays';

/**
 * Query of the traffic report for `date`: 24 = the last 24 hours, 4 = the picked days, -1 = all,
 * any other number = that many days, today included. Null while a picked range is incomplete.
 */
export const buildRange = ({ date, start_date, end_date }) => {
  const now = dayjs().toISOString();
  if (date === 24)
    return {
      start_date: dayjs().subtract(24, 'hour').toISOString(),
      end_date: now,
      trunc: 'hour'
    };
  if (date === 4) {
    if (!start_date || !end_date) return null;
    return {
      start_date: startOfDay(start_date),
      end_date: endOfDay(end_date),
      trunc: 'day'
    };
  }
  if (date === -1) return { start_date: null, end_date: now, trunc: 'day' };
  return {
    start_date: startOfDay(today().subtract(date - 1, 'day')),
    end_date: now,
    trunc: date === 1 ? 'hour' : 'day'
  };
};
