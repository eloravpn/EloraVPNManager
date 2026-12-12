import { forwardRef, useImperativeHandle, useRef, useState } from 'react';
import { LoadingButton } from '@mui/lab';
import { Alert, Button, Stack, Typography } from '@mui/material';
import Modal from 'components/modal_v2';
import { separateNum } from 'utils';
import { deliveryEstimate, segmentLabel } from '../campaignFormat';

// fetchCount() returns the recipient count for the current segment.
// Re-fetched every time the dialog opens, so the number is never stale.
const SendConfirm = forwardRef(
  ({ segment, segmentDays, fetchCount, onConfirm, submitting }, ref) => {
    const [state, setState] = useState({ status: 'idle', count: null });
    const modalRef = useRef(null);

    const load = async () => {
      setState({ status: 'loading', count: null });
      try {
        const count = await fetchCount();
        setState({ status: 'ready', count });
      } catch (err) {
        setState({ status: 'error', count: null });
      }
    };

    useImperativeHandle(ref, () => ({
      open() {
        load();
        modalRef.current?.open();
      },
      close() {
        modalRef.current?.close();
      }
    }));

    const ready = state.status === 'ready';
    const zero = ready && state.count === 0;

    let label = 'Send';
    if (ready && !zero) label = `Send to ${separateNum(state.count, ',', '')} users`;

    return (
      <Modal
        ref={modalRef}
        title="Send campaign"
        onBackClose
        dialogActions={
          <>
            <Button
              variant="outlined"
              onClick={() => modalRef.current?.close()}
              disabled={submitting}
            >
              Cancel
            </Button>
            <LoadingButton
              variant="contained"
              loading={submitting}
              disabled={!ready || zero || submitting}
              onClick={onConfirm}
            >
              {label}
            </LoadingButton>
          </>
        }
      >
        <Stack spacing={1.5}>
          <Typography variant="body2">Audience: {segmentLabel(segment, segmentDays)}</Typography>
          {state.status === 'loading' && (
            <Typography variant="body2">Counting recipients…</Typography>
          )}
          {state.status === 'error' && (
            <Alert
              severity="error"
              action={
                <Button size="small" onClick={load}>
                  Retry
                </Button>
              }
            >
              Could not count recipients.
            </Alert>
          )}
          {zero && (
            <Alert severity="warning">No users match this audience. Pick another one.</Alert>
          )}
          {ready && !zero && (
            <>
              <Typography variant="body2">
                {`${separateNum(state.count, ',', '')} recipients, ${deliveryEstimate(state.count)} to send.`}
              </Typography>
              <Typography variant="body2" color="text.secondary">
                Messages cannot be recalled once sent. You can cancel the ones still waiting from
                the campaigns list.
              </Typography>
            </>
          )}
        </Stack>
      </Modal>
    );
  }
);

export default SendConfirm;
