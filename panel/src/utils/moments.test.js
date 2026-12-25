import dayjs from 'dayjs';
import { fromPicked, fromPickedTime, showDay, showMoment, toPicked } from './moments';
import { setPreferences } from './preferences';

// Passes in any time zone: run with TZ=America/New_York too.
const at = (time_zone, date_format) => setPreferences({ time_zone, date_format });

afterEach(() => setPreferences(null));

test('one instant in two zones and both calendars', () => {
  at('Asia/Tehran', 'jalali');
  expect(showMoment('2026-12-24T21:00:00')).toBe('1405/10/4 00:30');
  expect(showMoment('2026-12-24T21:00:00.123456Z')).toBe('1405/10/4 00:30');
  at('Asia/Tehran', 'gregorian');
  expect(showMoment('2026-12-24T21:00:00')).toBe('2026-12-25 00:30');
  at('Europe/Berlin', 'gregorian');
  expect(showMoment('2026-12-24T21:00:00')).toBe('2026-12-24 22:00 GMT+1');
  expect(showMoment('2026-12-24T21:00:00', { time: false })).toBe('2026-12-24');
  expect(showMoment(null)).toBe('No Date');
  expect(showMoment('not a date')).toBe('No Date');
});

test('a file for Excel keeps the Gregorian calendar', () => {
  at('Asia/Tehran', 'jalali');
  expect(showMoment('2026-12-24T21:00:00', { calendar: 'gregorian' })).toBe('2026-12-25 00:30');
});

test('a whole day is never moved to another zone', () => {
  at('America/Los_Angeles', 'jalali');
  expect(showDay('2026-12-24')).toBe('1405/10/3');
  at('America/Los_Angeles', 'gregorian');
  expect(showDay('2026-12-24')).toBe('2026-12-24');
});

test.each(['Asia/Tehran', 'America/Los_Angeles', 'Asia/Beirut'])(
  'the picked day is the day shown, in %s',
  (zone) => {
    at(zone, 'gregorian');
    // 2026-03-29 has no midnight in Beirut
    ['2026-03-29', '2026-12-31'].forEach((day) => {
      const instant = fromPicked(dayjs(day), null).toISOString();
      expect(showMoment(instant, { time: false })).toBe(day);
      expect(toPicked(instant).format('YYYY-MM-DD')).toBe(day);
    });
  }
);

test('another day keeps the time of day', () => {
  at('Europe/Berlin', 'gregorian');
  const moved = fromPicked(dayjs('2026-07-01'), '2026-12-24T21:15:00');
  expect(moved.toISOString()).toBe('2026-07-01T20:15:00.000Z');
});

test('a picked time is read in the zone of the admin', () => {
  at('Europe/Berlin', 'gregorian');
  const picked = toPicked('2026-12-24T21:15:00');
  expect(picked.format('YYYY-MM-DD HH:mm')).toBe('2026-12-24 22:15');
  expect(fromPickedTime(picked).toISOString()).toBe('2026-12-24T21:15:00.000Z');
  expect(toPicked(null)).toBeNull();
  expect(toPicked('')).toBeNull();
});

test('a zone this browser does not know falls back to Tehran', () => {
  at('Mars/Olympus', 'gregorian');
  expect(showMoment('2026-12-24T21:00:00')).toBe('2026-12-25 00:30');
});
