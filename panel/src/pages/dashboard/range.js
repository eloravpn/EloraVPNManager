import dayjs from 'dayjs';
import { getBetweenDate } from 'utils'; // also adds the time zone plugins to dayjs

// The picked day as Tehran sees it, whatever zone the browser is in: the server groups by its days.
const inTehran = (day, time) =>
  dayjs.tz(`${dayjs(day).format('YYYY-MM-DD')} ${time}`, 'Asia/Tehran').toISOString();

// Builds the query for the selected range. Returns null when a custom range is incomplete.
export const buildRange = (values) => {
  const nowUtc = dayjs().utc();
  if (values.date === 24)
    return {
      start_date: nowUtc.subtract(24, 'hour').format('YYYY-MM-DD HH:mm'),
      end_date: nowUtc.format('YYYY-MM-DD HH:mm'),
      trunc: 'hour'
    };
  if (values.date === 1)
    return {
      end_date: dayjs().utc().format(),
      start_date: dayjs(dayjs().format('YYYY-MM-DD 00:00')).utc().format(),
      trunc: 'hour'
    };
  if (values.date === 7)
    return { end_date: getBetweenDate(1), start_date: getBetweenDate(7), trunc: 'day' };
  if (values.date >= 30)
    return {
      end_date: getBetweenDate(1),
      start_date: getBetweenDate(values.date),
      trunc: 'day'
    };
  if (values.date === 4) {
    if (!values.start_date || !values.end_date) return null;
    return {
      end_date: inTehran(values.end_date, '23:59:59.999'),
      start_date: inTehran(values.start_date, '00:00'),
      trunc: 'day'
    };
  }
  return null;
};
