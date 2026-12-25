import dayjs from 'dayjs';
import timezone from 'dayjs/plugin/timezone';
import utc from 'dayjs/plugin/utc';
import Moment from 'moment-jalaali';
import { parseServerTime } from 'utils';
import { DEFAULT_ZONE, preferences } from './preferences';

dayjs.extend(utc);
dayjs.extend(timezone);

const DAY = 'YYYY-MM-DD';

const parse = (value) => {
  if (value === null || value === undefined || value === '') return null;
  const instant = typeof value === 'string' ? parseServerTime(value) : dayjs(value);
  return instant.isValid() ? instant : null;
};

const inCalendar = (day, calendar) => {
  if (calendar !== 'jalali') return day;
  Moment.loadPersian({ usePersianDigits: false });
  return Moment(day, DAY).format('jYYYY/jM/jD');
};

const zoneLabel = (instant, timeZone) =>
  new Intl.DateTimeFormat('en-US', { timeZone, timeZoneName: 'short' })
    .formatToParts(instant.toDate())
    .find((part) => part.type === 'timeZoneName').value;

/** `HH:mm` of a server time in `zone`, by default the admin's. */
export const showClock = (value, zone = preferences().time_zone) =>
  parse(value)?.tz(zone).format('HH:mm') ?? '';

/**
 * A server time, a dayjs or a Date, in the admin's zone and calendar.
 * Outside Tehran the time carries its zone, because the rest of the team reads Tehran time.
 */
export const showMoment = (value, { time = true, calendar = preferences().date_format } = {}) => {
  const instant = parse(value);
  if (!instant) return 'No Date';
  const zone = preferences().time_zone;
  const day = inCalendar(instant.tz(zone).format(DAY), calendar);
  if (!time) return day;
  const label = zone === DEFAULT_ZONE ? '' : ` ${zoneLabel(instant, zone)}`;
  return `${day} ${showClock(instant)}${label}`;
};

/** A whole day (`YYYY-MM-DD`) in the admin's calendar. A day has no zone, so it never moves. */
export const showDay = (day) => inCalendar(day, preferences().date_format);

/** The instant at which clocks in `zone` show this day and time. */
export const instantOf = (day, time, zone) => {
  let instant = dayjs(dayjs.tz(`${day} ${time}`, zone).valueOf());
  // Where the clock jumps over midnight, the day starts an hour later.
  while (instant.tz(zone).format(DAY) < day) instant = instant.add(1, 'hour');
  return instant;
};

/** What a picker shows for an instant: the wall clock of the admin's zone. */
export const toPicked = (value) => {
  const instant = parse(value);
  return instant && dayjs(instant.tz(preferences().time_zone).format('YYYY-MM-DDTHH:mm:ss.SSS'));
};

/** The picked day in the admin's zone, at the time of day of `previous` or at its start. */
export const fromPicked = (picked, previous) => {
  const zone = preferences().time_zone;
  const time = parse(previous)?.tz(zone).format('HH:mm:ss.SSS') ?? '00:00';
  return instantOf(picked.format(DAY), time, zone);
};

/** The picked day and time, read in the admin's zone. */
export const fromPickedTime = (picked) =>
  instantOf(picked.format(DAY), picked.format('HH:mm:ss.SSS'), preferences().time_zone);
