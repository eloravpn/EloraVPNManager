import dayjs from 'dayjs';
import { setPreferences } from './preferences';
import { endOfDay, nextDay, startOfDay, today } from './tehranDays';

// Passes in any time zone: run with TZ=America/New_York too.
afterEach(() => {
  setPreferences(null);
  jest.useRealTimers();
});

test('day filters are Tehran days for everyone', () => {
  setPreferences({ time_zone: 'America/Los_Angeles', date_format: 'gregorian' });
  expect(startOfDay(dayjs('2026-12-24'))).toBe('2026-12-23T20:30:00.000Z');
  expect(endOfDay(dayjs('2026-12-24'))).toBe('2026-12-24T20:29:59.999Z');
  expect(nextDay(dayjs('2026-12-24'))).toBe('2026-12-24T20:30:00.000Z');
  // the picker may give any time of that day
  expect(startOfDay(dayjs('2026-12-24T23:50'))).toBe('2026-12-23T20:30:00.000Z');
});

test('no day gives no filter', () => {
  [startOfDay, endOfDay, nextDay].forEach((edge) => {
    expect(edge(null)).toBeNull();
    expect(edge(dayjs('nothing'))).toBeNull();
  });
});

test('today is the day it is in Tehran', () => {
  jest.useFakeTimers('modern').setSystemTime(new Date('2026-12-23T20:45:00.000Z'));
  expect(today().format('YYYY-MM-DD')).toBe('2026-12-24');
});
