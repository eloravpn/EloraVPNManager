import dayjs from 'dayjs';
import { getDayPersian, timeLeft } from 'utils';

// Passes in any time zone: run with TZ=America/New_York too.
test('a server time is shown in Tehran, a converted one stays as it is', () => {
  expect(getDayPersian('2026-12-24T10:00:00')).toBe('1405/10/3 13:30');
  expect(getDayPersian('2026-12-24T10:00:00.123456Z')).toBe('1405/10/3 13:30');
  expect(getDayPersian('2026-12-24T21:00:00')).toBe('1405/10/4 00:30');
  expect(getDayPersian('2026-12-24 10:00')).toBe('1405/10/3 10:00');
  expect(getDayPersian('2026-12-24', 'jYYYY/jM/jD')).toBe('1405/10/3');
  expect(getDayPersian(null)).toBe('No Date');
});

test('time left counts from the same instant the server means', () => {
  const now = dayjs('2026-12-24T10:00:00Z');
  const left = (expired_at, started_at = '2026-12-14T10:00:00') =>
    timeLeft({ expired_at, started_at }, now);

  expect(left(null)).toEqual({ label: 'No expiry', value: 0 });
  expect(left('2026-12-24T10:01:00').label).toBe('1 day');
  expect(left('2027-01-03T10:00:00')).toEqual({ label: '10 days', value: 50 });
  // expired a minute ago: neither "-0" nor "Infinity"
  expect(left('2026-12-24T09:59:00')).toEqual({ label: 'Expired', value: 100 });
  // no start at all, or one in the future, must not leave the bar outside 0-100
  expect(timeLeft({ expired_at: '2026-12-30T10:00:00' }, now).value).toBe(0);
  expect(left('2026-12-30T10:00:00', '2026-12-26T10:00:00').value).toBe(0);
});
