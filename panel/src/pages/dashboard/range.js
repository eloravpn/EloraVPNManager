import dayjs from 'dayjs';
import timezone from 'dayjs/plugin/timezone';
import utc from 'dayjs/plugin/utc';

dayjs.extend(utc);
dayjs.extend(timezone);

// Days are the ones of Tehran, whatever zone the browser is in: the server groups by them.
const inTehran = (day, time) =>
  dayjs.tz(`${dayjs(day).format('YYYY-MM-DD')} ${time}`, 'Asia/Tehran').toISOString();

const daysAgo = (count) => dayjs().tz('Asia/Tehran').subtract(count, 'day').format('YYYY-MM-DD');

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
      start_date: inTehran(start_date, '00:00'),
      end_date: inTehran(end_date, '23:59:59.999'),
      trunc: 'day'
    };
  }
  if (date === -1) return { start_date: null, end_date: now, trunc: 'day' };
  return {
    start_date: inTehran(daysAgo(date - 1), '00:00'),
    end_date: now,
    trunc: date === 1 ? 'hour' : 'day'
  };
};
