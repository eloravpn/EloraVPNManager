import dayjs from 'dayjs';
import { buildRange } from './range';

// Passes in any time zone: run with TZ=America/New_York too.
beforeEach(() => jest.useFakeTimers('modern'));
afterEach(() => jest.useRealTimers());

test('a custom range covers whole Tehran days, the last one included', () => {
  const day = dayjs('2026-12-06T17:42');
  expect(buildRange({ date: 4, start_date: day, end_date: day })).toEqual({
    start_date: '2026-12-05T20:30:00.000Z',
    end_date: '2026-12-06T20:29:59.999Z',
    trunc: 'day'
  });
  expect(buildRange({ date: 4, start_date: day, end_date: null })).toBeNull();
});

test.each([
  // 00:15 in Tehran: its 24th has begun, while it is still the 23rd in UTC
  ['2026-12-23T20:45:00.000Z', 1, '2026-12-23T20:30:00.000Z', 'hour'],
  ['2026-12-23T20:45:00.000Z', 7, '2026-12-17T20:30:00.000Z', 'day'],
  ['2026-12-24T10:00:00.000Z', 7, '2026-12-17T20:30:00.000Z', 'day'],
  ['2026-12-24T10:00:00.000Z', 30, '2026-11-24T20:30:00.000Z', 'day'],
  ['2026-12-24T10:00:00.000Z', 24, '2026-12-23T10:00:00.000Z', 'hour'],
  ['2026-12-24T10:00:00.000Z', -1, null, 'day']
])('at %s, range %s runs from Tehran midnight until now', (now, date, start_date, trunc) => {
  jest.setSystemTime(new Date(now));
  expect(buildRange({ date })).toEqual({ start_date, end_date: now, trunc });
});
