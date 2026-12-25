import dayjs from 'dayjs';
import { instantOf } from './moments';

// Reports and filters use the days of Tehran for every admin, whatever their own zone:
// otherwise two admins would see different totals for the same day. The server groups by them.
const TEHRAN = 'Asia/Tehran';

const midnight = (picked, plus = 0) => {
  if (!picked || !dayjs(picked).isValid()) return null;
  return instantOf(dayjs(picked).add(plus, 'day').format('YYYY-MM-DD'), '00:00', TEHRAN);
};

export const startOfDay = (picked) => midnight(picked)?.toISOString() ?? null;

export const nextDay = (picked) => midnight(picked, 1)?.toISOString() ?? null;

export const endOfDay = (picked) =>
  midnight(picked, 1)?.subtract(1, 'millisecond').toISOString() ?? null;

export const today = () => dayjs(dayjs().tz(TEHRAN).format('YYYY-MM-DD'));
