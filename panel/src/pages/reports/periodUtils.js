import dayjs from 'dayjs';

const dayStart = (value, plus = 0) =>
  value && dayjs(value).isValid()
    ? dayjs(value).add(plus, 'day').startOf('day').toISOString()
    : null;

/** Whole days in the admin's time zone. The server leaves the end out, so it is the next midnight. */
export const periodParams = ({ start_date, end_date }) => ({
  start_date: dayStart(start_date),
  end_date: dayStart(end_date, 1)
});

/**
 * Names and reasons are written by other people: Excel would run a cell that starts like a formula.
 * A tab, a line break or `;` could start a new cell inside the text, so they become spaces.
 */
const csvCell = (value) => {
  if (typeof value === 'number') return String(value);
  const text = String(value ?? '')
    .replace(/[\t\r\n;]+/g, ' ')
    .trim();
  const safe = /^[=+\-@＝＋－＠]/.test(text) ? `'${text}` : text;
  return `"${safe.replace(/"/g, '""')}"`;
};

// Excel needs the mark at the start to read Persian text
export const toCsv = (rows) =>
  `\uFEFF${rows.map((row) => row.map(csvCell).join(',')).join('\r\n')}`;

export const downloadCsv = (name, rows) => {
  const url = URL.createObjectURL(new Blob([toCsv(rows)], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
};
