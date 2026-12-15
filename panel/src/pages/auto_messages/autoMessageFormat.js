import { visibleLength } from '../campaigns/telegramHtml';
import { separateNum } from 'utils';

export const KINDS = {
  renew_early: { title: 'Renew early', renewOnly: true },
  test_to_paid: { title: 'Test to paid', renewOnly: false },
  win_back: { title: 'Win back', renewOnly: false }
};

// The same limits as the server (spec section 6).
export const RANGES = {
  renew_early: { days: [3, 14] },
  test_to_paid: { days: [0, 14] },
  win_back: { days: [7, 365], repeat_days: [30, 365] },
  daily_limit: [1, 1000]
};

export const CODE_TOKEN = '{discount_code}';
const NAME_TOKEN = '{first_name}';
const SERVICE_TOKEN = '{service_name}';
const DAYS_TOKEN = '{days_left}';
const TEXT_LIMIT = 4096;

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const count = (text, token) => text.split(token).length - 1;

export const summary = ({ kind, days, repeat_days: repeatDays }) => {
  if (kind === 'renew_early') {
    return `Sent ${plural(days, 'day')} before a service ends, unless it is already renewed.`;
  }
  if (kind === 'test_to_paid') {
    return days === 0
      ? 'Sent when a free test ends, if they never bought.'
      : `Sent ${plural(days, 'day')} after a free test ends, if they never bought.`;
  }
  return (
    `Sent ${plural(days, 'day')} after a customer's last service ended, if they have no active ` +
    `service. Repeats every ${plural(repeatDays ?? 90, 'day')}, at most 3 times.`
  );
};

export const percent = (used, sent) => (sent > 0 ? `${Math.round((100 * used) / sent)}%` : '0');

export const resultsLine = ({ sent, used, sales, cost }) =>
  `${separateNum(sent, ',', '')} sent · ${separateNum(used, ',', '')} used (${percent(
    used,
    sent
  )}) · ${separateNum(sales)} sales · ${separateNum(cost)} cost`;

export const confirmText = (matching, limit, hasRules) => {
  const who =
    matching === 1
      ? '1 customer matches now.'
      : `${separateNum(matching, ',', '')} customers match now.`;
  const per =
    matching > limit
      ? `Up to ${separateNum(limit, ',', '')} are sent per day, so the rest follow on the next days.`
      : `Up to ${separateNum(limit, ',', '')} are sent per day.`;
  const rules = hasRules
    ? " The count does not apply the offer's own rules, so fewer may receive it."
    : '';
  return `${who} ${per}${rules}`;
};

// What the card says when it is on but cannot send.
export const notSending = ({ enabled, blocked_reason: reason }) =>
  enabled && reason ? `On, but not sending: ${reason}` : null;

// Same arithmetic as the server's validate_message: every placeholder counts as its longest value.
export const messageLength = (message) => {
  const names = count(message, NAME_TOKEN);
  const codes = count(message, CODE_TOKEN);
  const services = count(message, SERVICE_TOKEN);
  const days = count(message, DAYS_TOKEN);
  const visible = visibleLength(message) + names * 64 + codes * 32 + services * 128 + days * 2;
  const raw =
    [...message].length +
    names * (192 - NAME_TOKEN.length) +
    codes * (32 - CODE_TOKEN.length) +
    services * (384 - SERVICE_TOKEN.length) +
    days * (2 - DAYS_TOKEN.length);
  return { visible, raw, limit: TEXT_LIMIT, over: visible > TEXT_LIMIT || raw > TEXT_LIMIT };
};

export const messageProblems = (kind, message) => {
  const problems = [];
  if (!message.includes(CODE_TOKEN)) problems.push(`The message must contain ${CODE_TOKEN}`);
  if (!KINDS[kind].renewOnly) {
    [SERVICE_TOKEN, DAYS_TOKEN].forEach((token) => {
      if (message.includes(token)) {
        problems.push(`${token} can only be used in the renewal reminder`);
      }
    });
  }
  if (messageLength(message).over)
    problems.push(`The message is longer than ${TEXT_LIMIT} characters`);
  return problems;
};

export const settingsProblems = (kind, { days, repeat_days: repeatDays, daily_limit: limit }) => {
  const problems = [];
  const check = (label, value, [low, high]) => {
    if (!Number.isInteger(value) || value < low || value > high) {
      problems.push(`${label} must be between ${low} and ${high}`);
    }
  };
  check('Days', days, RANGES[kind].days);
  if (kind === 'win_back') check('Repeat after days', repeatDays, RANGES.win_back.repeat_days);
  check('Daily limit', limit, RANGES.daily_limit);
  return problems;
};

// The preview fills the renewal-only placeholders; the code and name go through Preview itself.
export const sampleText = (kind, message, days) =>
  KINDS[kind].renewOnly
    ? message.split(SERVICE_TOKEN).join('Sample service').split(DAYS_TOKEN).join(String(days))
    : message;
