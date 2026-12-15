export const SEGMENTS = [
  { id: 'all', label: 'All users', needsDays: false },
  { id: 'active', label: 'Users with an active service', needsDays: false },
  { id: 'has_balance', label: 'Users with a balance', needsDays: false },
  { id: 'expired_recently', label: 'Expired in the last {n} days', needsDays: true },
  { id: 'expiring_soon', label: 'Expiring in the next {n} days', needsDays: true },
  { id: 'never_bought', label: 'Never bought', needsDays: false },
  { id: 'lapsed_buyers', label: 'Bought before, not in the last {n} days', needsDays: true }
];

export const segmentLabel = (segment, days) => {
  const found = SEGMENTS.find((s) => s.id === segment);
  if (!found) return segment;
  return found.label.replace('{n}', days ?? '');
};

const formatMinutes = (minutes) => {
  if (minutes < 60) return `about ${minutes} min`;
  const hours = Math.floor(minutes / 60);
  return `about ${hours} h ${minutes % 60} min`;
};

// The job sends about `perMinute` messages a minute (60 by default).
export const deliveryEstimate = (count, perMinute = 60) => {
  if (count <= perMinute) return 'under a minute';
  return formatMinutes(Math.ceil(count / perMinute));
};

// Telegram limits: 4096 for text, 1024 for a photo caption. Each {first_name}
// can be a 32-character name, 64 UTF-16 units, so every placeholder keeps 64 back.
// Each {discount_code} keeps 32 back, the longest code.
export const limitFor = ({ hasPhoto = false, placeholders = 0, codes = 0 } = {}) => {
  const base = hasPhoto ? 1024 : 4096;
  return base - placeholders * 64 - codes * 32;
};

export const CODE_TOKEN = '{discount_code}';
export const countCodes = (text) => text.split(CODE_TOKEN).length - 1;

// FastAPI sends `detail` as a string or as a list of validation errors. Never render it raw.
export const errorDetail = (err, fallback) => {
  const detail = err?.response?.data?.detail;
  if (Array.isArray(detail)) return detail.map((item) => item.msg).join('. ') || fallback;
  return typeof detail === 'string' && detail ? detail : fallback;
};
