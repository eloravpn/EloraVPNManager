import { forwardRef, useImperativeHandle, useRef, useState } from 'react';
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
import Modal from 'components/modal_v2';
import Button from 'components/button';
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

const HostCheckDialog = forwardRef((props, ref) => {
  const modalRef = useRef();
  const request = useRef();
  const latest = useRef(0);
  const [state, setState] = useState({});
  const { hostName, loading, steps, error } = state;

  // only the latest run may answer, so one that was closed or repeated is ignored
  const start = () => {
    const { url, body, hostName } = request.current;
    const id = ++latest.current;
    const show = (result) => {
      if (id === latest.current) setState({ hostName, ...result });
    };
    show({ loading: true });
    HttpService()
      // the dialog shows the error itself, so no toast
      .post(url, body, { quiet: true })
      .then(({ data }) =>
        show(Array.isArray(data?.steps) ? { steps: data.steps } : { error: FAILED })
      )
      .catch((err) => {
        const detail = err?.response?.data?.detail;
        // a validation error has a list here
        show({ error: typeof detail === 'string' ? detail : FAILED });
      });
  };

  useImperativeHandle(ref, () => ({
    run(url, body, hostName) {
      request.current = { url, body, hostName };
      modalRef.current.open();
      start();
    }
  }));

  return (
    <Modal
      ref={modalRef}
      title="Connection test"
      maxWidth="sm"
      dialogActions={
        <Button onClick={start} disabled={loading}>
          Test again
        </Button>
      }
    >
      <Box role="status" sx={{ overflowWrap: 'anywhere' }}>
        {loading ? (
          <>
            <Typography mb={2}>Checking {hostName}...</Typography>
            <LinearProgress aria-label="Checking" />
          </>
        ) : (
          <>
            <Typography variant="subtitle1">{hostName}</Typography>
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
    </Modal>
  );
});

export default HostCheckDialog;
