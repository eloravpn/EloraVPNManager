const DEFAULTS = { time_zone: 'Asia/Tehran', date_format: 'jalali', rows_per_page: 10 };

let current = DEFAULTS;

/** The signed-in admin's choices, for code outside React too. Without an admin: the defaults. */
export const preferences = () => current;

export const setPreferences = (values) => {
  current = Object.fromEntries(
    Object.entries(DEFAULTS).map(([name, value]) => [name, values?.[name] ?? value])
  );
};
