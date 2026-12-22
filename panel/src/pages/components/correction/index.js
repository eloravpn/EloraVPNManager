import { Alert, Box, Stack, TextField, Typography } from '@mui/material';
import Button from 'components/button';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import Loading from 'components/loading';
import Modal from 'components/modal_v2';
import { forwardRef, useImperativeHandle, useRef, useState } from 'react';
import { separateNum } from 'utils';

const MIN_REASON = 3;

export const BalanceChange = ({ balance, change }) => {
  const after = balance + change;
  return (
    <Stack spacing={0.5}>
      {[
        ['Balance now', balance],
        ['Change', change],
        ['Balance after', after]
      ].map(([label, value]) => (
        <Box key={label} display="flex" justifyContent="space-between">
          <Typography color="text.secondary">{label}</Typography>
          <Typography fontWeight={700} color={value < 0 ? 'error' : undefined}>
            {separateNum(value)}
          </Typography>
        </Box>
      ))}
      {after < 0 && change < 0 && (
        <Alert severity="warning">The customer will owe {separateNum(-after)}.</Alert>
      )}
    </Stack>
  );
};

/** Money already moved by hand, so the same amount is not returned twice. */
export const RecentChanges = ({ rows }) =>
  rows.length > 0 && (
    <Alert severity="warning">
      Latest manual changes to this customer&apos;s balance. Check that the same money is not
      returned twice:
      {rows.map((row) => (
        <Typography key={row.id} variant="body2">
          {row.created_at.slice(0, 10)}: {separateNum(row.amount)}, {row.reason}
        </Typography>
      ))}
    </Alert>
  );

/** Confirms a cancel or a reversal: `<url>/<id>/<action>`, after showing what it changes. */
const Correction = forwardRef(({ title, url, action, note, submitLabel, onDone }, ref) => {
  const modalRef = useRef();
  const requestRef = useRef(0);
  const [id, setId] = useState(null);
  const [preview, setPreview] = useState(null);
  const [reason, setReason] = useState('');
  const [isSaving, setIsSaving] = useState(false);

  useImperativeHandle(ref, () => ({
    open(rowId) {
      const request = ++requestRef.current;
      setId(rowId);
      setPreview(null);
      setReason('');
      modalRef.current.open();
      HttpService()
        .get(`${url}/${rowId}/${action}-preview`)
        .then((res) => request === requestRef.current && setPreview(res.data))
        .catch((err) => {
          if (request !== requestRef.current) return;
          Http.error(err);
          modalRef.current.close();
        });
    }
  }));

  const handleSubmit = () => {
    setIsSaving(true);
    HttpService()
      .post(`${url}/${id}/${action}`, { reason: reason.trim() })
      .then((res) => {
        Http.success(res);
        modalRef.current.close();
        onDone(res.data);
      })
      .catch((err) => Http.error(err))
      .finally(() => setIsSaving(false));
  };

  const canSubmit = preview && !isSaving && reason.trim().length >= MIN_REASON;

  return (
    <Modal
      ref={modalRef}
      popup
      maxWidth="sm"
      title={`${title} #${id}`}
      dialogActions={
        <>
          <Button variant="text" onClick={() => modalRef.current.close()}>
            Close
          </Button>
          <Button color="error" isLoading={isSaving} disabled={!canSubmit} onClick={handleSubmit}>
            {submitLabel}
          </Button>
        </>
      }
    >
      {preview ? (
        <Stack spacing={2}>
          <BalanceChange balance={preview.balance} change={preview.change} />
          {note && <Alert severity="info">{note}</Alert>}
          <RecentChanges rows={preview.recent_adjustments} />
          <TextField
            label="Reason (the customer sees it)"
            required
            multiline
            minRows={2}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            inputProps={{ maxLength: 300 }}
          />
        </Stack>
      ) : (
        <Loading size={35} />
      )}
    </Modal>
  );
});

export const CancelOrder = forwardRef((props, ref) => (
  <Correction
    ref={ref}
    title="Cancel order"
    url="orders"
    action="cancel"
    submitLabel="Cancel this order"
    {...props}
  />
));

export const ReversePayment = forwardRef((props, ref) => (
  <Correction
    ref={ref}
    title="Reverse payment"
    url="payments"
    action="reverse"
    submitLabel="Reverse this payment"
    note="The payment and its bonus leave the balance. An order bought with it is not canceled."
    {...props}
  />
));

export const canCancelOrder = (order) => ['OPEN', 'PENDING', 'PAID'].includes(order?.status);
