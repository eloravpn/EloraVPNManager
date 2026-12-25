export const DEFAULT_ZONE = 'Asia/Tehran';

const DEFAULTS = { time_zone: DEFAULT_ZONE, date_format: 'jalali', rows_per_page: 10 };

let current = DEFAULTS;

/** The signed-in admin's choices, for code outside React too. Without an admin: the defaults. */
export const preferences = () => current;

// The zone was picked in another browser, perhaps a newer one.
const isKnownZone = (timeZone) => {
  try {
    return Boolean(new Intl.DateTimeFormat('en-US', { timeZone }));
  } catch (e) {
    return false;
  }
};

export const setPreferences = (values) => {
  current = Object.fromEntries(
    Object.entries(DEFAULTS).map(([name, value]) => [name, values?.[name] ?? value])
  );
  if (!isKnownZone(current.time_zone)) current.time_zone = DEFAULT_ZONE;
};
