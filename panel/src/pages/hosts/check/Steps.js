import {
  Box,
  LinearProgress,
  List,
  ListItem,
  ListItemIcon,
  ListItemText,
  Typography
} from '@mui/material';
import { Cancel, CheckCircle, RemoveCircleOutline, Warning } from '@mui/icons-material';
import HttpService from 'components/httpService';

const TITLES = {
  address: 'Address',
  port: 'Port',
  https: 'HTTPS certificate',
  sign_in: 'Sign-in',
  version: 'x-ui version',
  xray: 'Xray',
  inbounds: 'Inbounds',
  customer_addresses: 'Customer addresses'
};

const STATUSES = {
  ok: { text: 'OK', Icon: CheckCircle, color: 'success' },
  warn: { text: 'Warning', Icon: Warning, color: 'warning' },
  fail: { text: 'Failed', Icon: Cancel, color: 'error' },
  skipped: { text: 'Skipped', Icon: RemoveCircleOutline, color: 'disabled' }
};

const FAILED = 'The check could not run. Try again.';

/** The answer of a check, or `{ error }`; it never rejects. */
export const runCheck = (url, body) =>
  HttpService()
    // the error is shown with the steps, so no toast
    .post(url, body, { quiet: true })
    .then(({ data }) => (Array.isArray(data?.steps) ? data : { error: FAILED }))
    .catch((err) => {
      const detail = err?.response?.data?.detail;
      // a validation error has a list here
      const text = Array.isArray(detail)
        ? detail.map(({ loc, msg }) => `${loc?.[1] ?? ''} ${msg}`.trim()).join('. ')
        : detail;
      return { error: typeof text === 'string' && text ? text : FAILED };
    });

const Steps = ({ hostName, loading, steps, error }) => (
  <Box role="status" sx={{ overflowWrap: 'anywhere' }}>
    {loading ? (
      <>
        <Typography mb={2}>Checking {hostName}...</Typography>
        <LinearProgress aria-label="Checking" />
      </>
    ) : (
      <>
        {hostName && <Typography variant="subtitle1">{hostName}</Typography>}
        {error && <Typography color="error">{error}</Typography>}
        {steps && (
          <List dense disablePadding>
            {steps.map(({ key, status, message }) => {
              const { text, Icon, color } = STATUSES[status];
              return (
                <ListItem key={key} disableGutters alignItems="flex-start">
                  <ListItemIcon sx={{ minWidth: 36 }}>
                    <Icon color={color} />
                  </ListItemIcon>
                  <ListItemText primary={`${TITLES[key]}: ${text}`} secondary={message} />
                </ListItem>
              );
            })}
          </List>
        )}
      </>
    )}
  </Box>
);

export default Steps;
