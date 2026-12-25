// for a browser that cannot list its zones
const COMMON = [
  'Asia/Tehran',
  'Asia/Dubai',
  'Asia/Istanbul',
  'Asia/Kabul',
  'Europe/Istanbul',
  'Europe/London',
  'Europe/Berlin',
  'Europe/Paris',
  'Europe/Moscow',
  'America/New_York',
  'America/Toronto',
  'America/Los_Angeles',
  'Australia/Sydney'
];

/** Every zone to choose from, always with UTC and the saved one. */
export const timeZones = (saved) => {
  const known = Intl.supportedValuesOf ? Intl.supportedValuesOf('timeZone') : COMMON;
  return [...new Set([...known, 'UTC', saved].filter(Boolean))].sort();
};
