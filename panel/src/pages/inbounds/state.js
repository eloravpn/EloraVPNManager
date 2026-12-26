import { Stack, Typography } from '@mui/material';
import Chip from 'components/chip';
import Tooltip from 'components/tooltip';
import dayjs from 'dayjs';
import { parseServerTime } from 'utils';
import { showMoment } from 'utils/moments';

const state = (text, color, note = '') => ({ text, color, note });

export const MAY_WORK = 'Off, accounts may still work on the server';
const turningOff = state('Turning off', 'warning');
const mayWork = state(MAY_WORK, 'warning');

/** Whether the accounts of an inbound are on; `accounts_off` is what x-ui still has to do. */
export const accountsState = ({ enable, accounts_off, host }) => {
  if (enable && host.enable) return state('On', 'success');
  if (accounts_off === 'pending') return turningOff;
  if (accounts_off !== 'done') return mayWork;
  // its own switch is on: it comes back with the host
  return state(enable ? 'Off: host is off' : 'Off', 'default');
};

/** The same for a host, by its own switch: an on host may have an inbound still turning off. */
export const hostAccounts = ({ enable, accounts_off }) => {
  if (enable) return state('On', 'success');
  if (accounts_off === 'pending') return turningOff;
  return accounts_off === 'unknown' ? mayWork : state('Off', 'default');
};

/** What x-ui says about an inbound. */
export const inboundState = (row) => {
  const { host, x_ui_state, missing_since, other_protocol, type, protocol } = row;
  if (!host.enable) return state('Host is off', 'default');
  if (x_ui_state === 'missing')
    return state(
      'Missing in x-ui',
      'error',
      `Not found since ${showMoment(missing_since)}. Accounts are not changed.`
    );
  if (x_ui_state === 'other_type')
    return state(
      'Other type in x-ui',
      'error',
      `x-ui now has ${other_protocol} under this ID. Accounts are not changed. If the inbound has another ID in x-ui now, edit the ID here. Removing it also deletes its links.`
    );
  if (host.last_error) {
    const since = host.last_contact_at ? `Since ${showMoment(host.last_contact_at)}. ` : '';
    return state('Not reached', 'warning', since + host.last_error);
  }
  if (x_ui_state === 'not_read') return state('Not read yet', 'default');
  if (x_ui_state === 'off') return state('Off in x-ui', 'warning');
  return state(
    'OK',
    'success',
    type === protocol ? '' : `Entered as ${type}, x-ui says ${protocol}.`
  );
};

const age = (time) => {
  // the server's clock may be a little ahead: below one minute covers that too
  const minutes = dayjs().diff(parseServerTime(time), 'minute');
  if (minutes < 1) return 'Just now';
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  return `${days} day${days === 1 ? '' : 's'} ago`;
};

export const hostContact = ({ last_contact_at, last_error }) => {
  const color = last_error ? 'warning' : 'default';
  if (!last_contact_at) return state('Never', color, last_error || '');
  if (last_error)
    return state(`Not reached since ${showMoment(last_contact_at)}`, color, last_error);
  return state(age(last_contact_at), color);
};

/** Whether customers get a link; the same rule as `/sub` in the server. */
export const linkState = (link, inbound) => {
  if (!link.enable) return state('Not shown: link is off', 'default');
  if (!inbound.enable) return state('Not shown: accounts are off', 'default');
  if (!inbound.host.enable) return state('Not shown: host is off', 'default');
  if (!link.pinned && inbound.off_in_x_ui) return state('Not shown: off in x-ui', 'default');
  if (link.problem) return state('Not shown: has a problem', 'error');
  return link.develop ? state('Test only', 'warning') : state('Shown', 'success');
};

/** A state in a list. A phone has no tooltips, so there the note takes the lines it needs. */
export const StateCell = ({ text, color, note, wrap }) => (
  <Tooltip title={note} fullWidth>
    <Stack alignItems="flex-start" minWidth={0}>
      <Chip
        size="small"
        color={color}
        label={text}
        sx={{
          m: 0,
          height: 'auto',
          minHeight: 24,
          '& .MuiChip-label': { whiteSpace: { xs: 'normal', sm: wrap ? 'normal' : 'nowrap' } }
        }}
      />
      {note && (
        <Typography
          variant="caption"
          color="text.secondary"
          maxWidth="100%"
          overflow="hidden"
          textOverflow="ellipsis"
          whiteSpace={{ xs: 'normal', sm: 'nowrap' }}
        >
          {note}
        </Typography>
      )}
    </Stack>
  </Tooltip>
);
