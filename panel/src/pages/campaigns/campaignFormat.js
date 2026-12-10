export const SEGMENTS = [
  { id: 'all', label: 'All users', needsDays: false },
  { id: 'active', label: 'Users with an active service', needsDays: false },
  { id: 'has_balance', label: 'Users with a balance', needsDays: false },
  { id: 'expired_recently', label: 'Expired in the last {n} days', needsDays: true },
  { id: 'expiring_soon', label: 'Expiring in the next {n} days', needsDays: true },
  { id: 'never_bought', label: 'Never bought', needsDays: false },
  { id: 'lapsed_buyers', label: 'Bought before, not in the last {n} days', needsDays: true },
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

// Telegram limits: 4096 for text, 1024 for a photo caption. A {first_name}
// placeholder can grow by up to 200 characters, so it keeps 200 back.
export const limitFor = ({ hasPhoto = false, hasPlaceholder = false } = {}) => {
  const base = hasPhoto ? 1024 : 4096;
  return hasPlaceholder ? base - 200 : base;
};
