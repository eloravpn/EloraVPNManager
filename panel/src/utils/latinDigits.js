const PERSIAN = '۰۱۲۳۴۵۶۷۸۹';
const ARABIC = '٠١٢٣٤٥٦٧٨٩';

/**
 * A password typed on a Persian keyboard, pasted or filled in by the browser must be the same
 * password, so digits are always sent as 0-9.
 */
export const latinDigits = (text) =>
  text.replace(/[۰-۹]/g, (d) => PERSIAN.indexOf(d)).replace(/[٠-٩]/g, (d) => ARABIC.indexOf(d));
