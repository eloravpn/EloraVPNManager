import dayjs from 'dayjs';
import * as Yup from 'yup';

// Same alphabet the server uses for personal codes: no 0 O 1 I L.
const ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';
const CHANNEL_RE = /^(?:(?:https?:\/\/)?(?:www\.)?t\.me\/)?@?[A-Za-z][A-Za-z0-9_]{4,31}\/?$/;
const CODE_RE = /^[A-Za-z0-9_-]{4,32}$/;

const NUMBER_FIELDS = [
  'max_discount',
  'min_order_amount',
  'max_order_amount',
  'min_total_spent',
  'max_total_spent',
  'min_purchases',
  'max_purchases',
  'min_balance',
  'max_balance',
  'min_member_days',
  'max_member_days',
  'max_uses',
  'valid_days'
];

export const emptyValues = () => ({
  name: '',
  kind: 'shared',
  code: '',
  discount_type: 'percent',
  discount_value: '',
  starts_at: null,
  ends_at: null,
  all_services: true,
  service_ids: [],
  first_purchase_only: false,
  stacks_with_service_discount: true,
  channel: '',
  max_uses_per_user: 1,
  ...Object.fromEntries(NUMBER_FIELDS.map((field) => [field, '']))
});

const fmt = (value) => Number(value).toLocaleString('en-US');

// Empty means "not set" (null). 0 is a real value: max_purchases 0 is first purchase only.
const numberOrNull = (value) =>
  value === '' || value === null || value === undefined ? null : Number(value);

// The server stores naive UTC and sends no zone, so read it as UTC.
export const parseServerTime = (value) => {
  if (!value) return null;
  return dayjs(/(Z|[+-]\d\d:?\d\d)$/.test(value) ? value : `${value}Z`);
};

const toServerTime = (value) =>
  value && dayjs(value).isValid() ? dayjs(value).toISOString() : null;

export const toFormValues = (offer) => ({
  ...emptyValues(),
  ...Object.fromEntries(
    NUMBER_FIELDS.map((field) => [field, offer[field] === null ? '' : offer[field]])
  ),
  name: offer.name,
  kind: offer.kind,
  code: offer.code ?? '',
  discount_type: offer.discount_type,
  discount_value: offer.discount_value,
  starts_at: parseServerTime(offer.starts_at),
  ends_at: parseServerTime(offer.ends_at),
  all_services: offer.all_services,
  service_ids: offer.service_ids ?? [],
  first_purchase_only: offer.max_purchases === 0,
  // that one switch owns the purchase count while it is on
  max_purchases: offer.max_purchases === 0 ? '' : offer.max_purchases ?? '',
  stacks_with_service_discount: offer.stacks_with_service_discount,
  channel: offer.channel ?? '',
  max_uses_per_user: offer.max_uses_per_user
});

export const toPayload = (values) => {
  const payload = {
    name: values.name.trim(),
    kind: values.kind,
    discount_type: values.discount_type,
    discount_value: Number(values.discount_value),
    starts_at: toServerTime(values.starts_at),
    ends_at: toServerTime(values.ends_at),
    all_services: values.all_services,
    service_ids: values.all_services ? [] : values.service_ids,
    stacks_with_service_discount: values.stacks_with_service_discount,
    channel: values.channel && values.channel.trim() ? values.channel.trim() : null,
    max_uses_per_user: values.kind === 'personal' ? 1 : Number(values.max_uses_per_user) || 1,
    code: values.kind === 'shared' ? values.code.trim().toUpperCase() : null
  };
  NUMBER_FIELDS.forEach((field) => {
    payload[field] = numberOrNull(values[field]);
  });
  if (values.discount_type === 'fixed') payload.max_discount = null;
  if (values.kind === 'shared') payload.valid_days = null;
  if (values.first_purchase_only) {
    payload.min_purchases = null;
    payload.max_purchases = 0;
  }
  return payload;
};

const optional = (min, max) => {
  let rule = Yup.number()
    .transform((value, original) =>
      original === '' || original === null || original === undefined ? null : value
    )
    .nullable()
    .typeError('Enter a number')
    .integer('Whole numbers only')
    .min(min, `At least ${min}`);
  if (max !== undefined) rule = rule.max(max, `At most ${max}`);
  return rule;
};

// "maximum below minimum" lives on the maximum field
const notBelow = (minField) =>
  function check(value) {
    const low = numberOrNull(this.parent[minField]);
    const high = numberOrNull(value);
    return low === null || high === null || high >= low;
  };

const pair = (maxField, minField, label) => ({
  [minField]: optional(0),
  [maxField]: optional(0).test(
    'not-below',
    `Maximum is below the minimum ${label}`,
    notBelow(minField)
  )
});

export const offerSchema = Yup.object({
  name: Yup.string().trim().required('Name is required').max(128, 'At most 128 characters'),
  kind: Yup.string().oneOf(['shared', 'personal']),
  code: Yup.string().when('kind', {
    is: 'shared',
    then: (schema) =>
      schema.required('A code is required').matches(CODE_RE, '4-32 letters, digits, _ or -'),
    otherwise: (schema) => schema
  }),
  discount_type: Yup.string().oneOf(['percent', 'fixed']),
  discount_value: Yup.number()
    .transform((value, original) => (original === '' || original === null ? undefined : value))
    .typeError('Enter a number')
    .required('Enter the discount')
    .integer('Whole numbers only')
    .min(1, 'At least 1')
    .when('discount_type', {
      is: 'percent',
      then: (schema) => schema.max(100, 'A percent is at most 100')
    }),
  max_discount: optional(1),
  starts_at: Yup.mixed().nullable(),
  ends_at: Yup.mixed()
    .nullable()
    .test('after-start', 'The end must be after the start', function check(value) {
      const start = this.parent.starts_at;
      return !value || !start || dayjs(value).isAfter(dayjs(start));
    }),
  service_ids: Yup.array().when('all_services', {
    is: false,
    then: (schema) => schema.min(1, 'Choose at least one service')
  }),
  ...pair('max_order_amount', 'min_order_amount', 'order amount'),
  ...pair('max_total_spent', 'min_total_spent', 'total spent'),
  ...pair('max_purchases', 'min_purchases', 'purchases'),
  ...pair('max_balance', 'min_balance', 'balance'),
  ...pair('max_member_days', 'min_member_days', 'days'),
  channel: Yup.string().test(
    'channel',
    'Use @name or a t.me link of a public channel',
    (value) => !value || !value.trim() || CHANNEL_RE.test(value.trim())
  ),
  max_uses: optional(1),
  max_uses_per_user: optional(1),
  valid_days: optional(1, 3650)
});

const otherConditions = (values) =>
  [
    'min_order_amount',
    'max_order_amount',
    'min_total_spent',
    'max_total_spent',
    'min_balance',
    'max_balance',
    'min_member_days',
    'max_member_days'
  ].filter((field) => numberOrNull(values[field]) !== null).length +
  (values.first_purchase_only
    ? 0
    : ['min_purchases', 'max_purchases'].filter((f) => numberOrNull(values[f]) !== null).length) +
  (values.channel && values.channel.trim() ? 1 : 0) +
  (values.stacks_with_service_discount ? 0 : 1);

// "20% off (up to 100,000) on 2 services, first purchase only, until 20 Dec, 100 uses"
export const offerSummary = (values) => {
  const value = numberOrNull(values.discount_value);
  if (value === null) return '';
  const count = values.service_ids.length;
  const where = values.all_services
    ? 'on all services'
    : `on ${count} service${count === 1 ? '' : 's'}`;
  const cap = numberOrNull(values.max_discount);
  const what =
    values.discount_type === 'percent'
      ? `${value}% off${cap ? ` (up to ${fmt(cap)})` : ''}`
      : `${fmt(value)} off`;
  const parts = [`${what} ${where}`];
  if (values.first_purchase_only) parts.push('first purchase only');
  const others = otherConditions(values);
  if (others) parts.push(`${others} other condition${others === 1 ? '' : 's'}`);
  if (values.ends_at && dayjs(values.ends_at).isValid()) {
    parts.push(`until ${dayjs(values.ends_at).format('D MMM')}`);
  }
  const uses = numberOrNull(values.max_uses);
  if (uses) parts.push(`${fmt(uses)} uses`);
  return parts.join(', ');
};

const compact = (n) => {
  if (n >= 1e6) return `${Number((n / 1e6).toFixed(1))}M`;
  if (n >= 1e3) return `${Number((n / 1e3).toFixed(1))}k`;
  return String(n);
};

// "20%, max 100k" or "50,000"
export const discountLabel = (offer) => {
  if (offer.discount_type === 'fixed') return fmt(offer.discount_value);
  return offer.max_discount
    ? `${offer.discount_value}%, max ${compact(offer.max_discount)}`
    : `${offer.discount_value}%`;
};

// Same order as the server: paused, ended, used up, scheduled, active.
export const offerState = (offer, now = dayjs()) => {
  const at = dayjs(now);
  const ends = parseServerTime(offer.ends_at);
  const starts = parseServerTime(offer.starts_at);
  if (!offer.active) return 'paused';
  if (ends && !at.isBefore(ends)) return 'ended';
  if (offer.max_uses !== null && offer.max_uses !== undefined && offer.used_count >= offer.max_uses)
    return 'used_up';
  if (starts && at.isBefore(starts)) return 'scheduled';
  return 'active';
};

const LABELS = {
  paused: 'Paused',
  ended: 'Ended',
  used_up: 'Used up',
  scheduled: 'Scheduled',
  active: 'Active'
};

export const statusLabel = (offer, now = dayjs()) => {
  const state = offerState(offer, now);
  const ends = parseServerTime(offer.ends_at);
  if (state === 'active' && ends) {
    const days = Math.ceil(ends.diff(dayjs(now), 'day', true));
    if (days <= 14) return days <= 1 ? 'Ends today' : `Ends in ${days} days`;
  }
  return LABELS[state];
};

export const codeLink = (botName, code) => `https://t.me/${botName}?start=c_${code}`;

export const generateCode = () => {
  const cryptoApi = globalThis.crypto || window.crypto;
  const bytes = new Uint32Array(8);
  cryptoApi.getRandomValues(bytes);
  return Array.from(bytes, (n) => ALPHABET[n % ALPHABET.length]).join('');
};

// FastAPI 422 detail: [{loc: ['body', field], msg}]. Field errors go next to the
// field; anything else (400, 409, whole-offer rules) shows as one message.
export const serverErrors = (err) => {
  const detail = err?.response?.data?.detail;
  const status = err?.response?.status;
  const fields = {};
  const general = [];
  if (Array.isArray(detail)) {
    detail.forEach((item) => {
      const field = Array.isArray(item.loc) ? item.loc[1] : undefined;
      if (typeof field === 'string' && field !== '__root__') fields[field] = item.msg;
      else general.push(item.msg);
    });
  } else if (status === 409) {
    fields.code = typeof detail === 'string' ? detail : 'This code is already used';
  } else if (typeof detail === 'string' && detail) {
    general.push(detail);
  }
  return { fields, message: general.join('. ') || null };
};

// Services a fixed discount would make free. The code applies to price minus the
// service's own discount; a service that is already free cannot be refused by it.
export const coveredServices = (discount, services) => {
  const amount = Number(discount);
  if (!(amount > 0)) return [];
  return services.filter((s) => {
    const base = Number(s.price || 0) - Number(s.discount || 0);
    return base > 0 && amount >= base;
  });
};
