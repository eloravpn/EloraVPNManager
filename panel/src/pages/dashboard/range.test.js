import dayjs from 'dayjs';
import { buildRange } from './range';

// Passes in any time zone: run with TZ=America/New_York too.
test('a custom range covers whole Tehran days, the last one included', () => {
  const day = dayjs('2026-12-06T17:42');
  expect(buildRange({ date: 4, start_date: day, end_date: day })).toEqual({
    start_date: '2026-12-05T20:30:00.000Z',
    end_date: '2026-12-06T20:29:59.999Z',
    trunc: 'day'
  });
  expect(buildRange({ date: 4, start_date: day, end_date: null })).toBeNull();
});
