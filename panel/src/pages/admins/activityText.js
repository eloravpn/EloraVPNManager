const shown = (value) => {
  if (value === true) return 'yes';
  if (value === false) return 'no';
  return value == null || value === '' ? 'empty' : String(value);
};
const words = (name) => name.replace(/_/g, ' ');

// { name: { old, new } } of what was changed; ids beside them are not changes
const changes = (details) => {
  const list = Object.entries(details || {})
    .filter(([, change]) => change && typeof change === 'object' && 'new' in change)
    .map(([name, change]) => `${words(name)}: ${shown(change.old)} to ${shown(change.new)}`);
  return list.length ? ` (${list.join(', ')})` : '';
};

const who = ({ actor, details }) =>
  actor || (details?.telegram_id ? `Telegram account ${details.telegram_id}` : 'Someone');
const whom = ({ target }) => target || 'an admin';
const whose = ({ actor, target }) => (actor && actor === target ? 'their own' : `${target}'s`);
const isOwn = ({ actor, target }) => !target || actor === target;
const numbered = (name, id) => (id == null ? name : `${name} #${id}`);

const bankAccount = (verb) => (row) =>
  `${who(row)} ${verb} ${numbered('bank account', row.details?.payment_account_id)}${changes(row.details)}`;

/** One sentence for each action the server records. */
export const ACTIONS = {
  sign_in: (row) => `${who(row)} signed in`,
  sign_in_throttled: ({ actor }) =>
    `Too many failed sign-ins ${actor ? `as ${actor}` : 'with an unknown username'}`,
  admin_created: (row) =>
    `${who(row)} added ${whom(row)}${row.details?.role ? ` as ${row.details.role}` : ''}`,
  admin_edited: (row) => `${who(row)} edited ${whose(row)} details${changes(row.details)}`,
  role_changed: (row) =>
    `${who(row)} changed the role of ${whom(row)}` +
    (row.details ? ` from ${row.details.old} to ${row.details.new}` : ''),
  admin_enabled: (row) => `${who(row)} enabled ${whom(row)}`,
  admin_disabled: (row) => `${who(row)} disabled ${whom(row)}`,
  password_changed: (row) => `${who(row)} changed their own password`,
  password_reset: (row) => `${who(row)} reset the password of ${whom(row)}`,
  signed_out_everywhere: (row) => `${who(row)} signed out everywhere`,
  telegram_linked: (row) =>
    `${who(row)} linked Telegram` +
    (row.details?.new ? ` account ${row.details.new}` : '') +
    (row.details?.old ? `, instead of ${row.details.old}` : ''),
  telegram_unlinked: (row) =>
    `${who(row)} unlinked ${isOwn(row) ? 'their own' : `${row.target}'s`} Telegram` +
    (row.details?.old ? ` account ${row.details.old}` : ''),
  settings_changed: (row) =>
    `${who(row)} changed settings${row.details?.keys ? `: ${row.details.keys.join(', ')}` : ''}`,
  payment_account_created: bankAccount('added'),
  payment_account_edited: bankAccount('edited'),
  payment_account_deleted: bankAccount('deleted'),
  order_edited: (row) =>
    `${who(row)} edited ${numbered('order', row.details?.order_id)}${changes(row.details)}`,
  first_owner_created: (row) => `The first owner ${whom(row)} was created from the server settings`,
  owner_recovered: (row) =>
    `The owner ${whom(row)} was ${row.details?.created ? 'created' : 'recovered'} with the server command`
};

export const activityText = (row) =>
  Object.hasOwn(ACTIONS, row.action) ? ACTIONS[row.action](row) : `${who(row)}: ${row.action}`;
