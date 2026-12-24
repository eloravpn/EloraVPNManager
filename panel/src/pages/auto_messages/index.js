import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  Stack,
  Switch,
  Typography
} from '@mui/material';
import { LoadingButton } from '@mui/lab';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Notification from 'components/toast';
import { getAutoMessages, saveAutoMessage } from 'services/autoMessageService';
import { separateNum } from 'utils';
import { errorDetail } from '../campaigns/campaignFormat';
import EditDialog from './EditDialog';
import { KINDS, confirmText, notSending, resultsLine, summary } from './autoMessageFormat';

const settingsPayload = (card, enabled) => ({
  enabled,
  offer_id: card.offer_id,
  days: card.days,
  repeat_days: card.repeat_days,
  daily_limit: card.daily_limit,
  message: card.message
});

const MessageCard = ({ card, busy, error, onToggle, onEdit }) => {
  const { title } = KINDS[card.kind];
  const warning = notSending(card);
  const periods = [
    ['Last 30 days', card.results.last_30_days],
    ['All time', card.results.all_time]
  ];
  return (
    <Card variant="outlined">
      <CardContent>
        <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={2}>
          <Typography variant="h5">{title}</Typography>
          <Stack direction="row" alignItems="center">
            <Typography variant="body2">{card.enabled ? 'On' : 'Off'}</Typography>
            <Switch
              checked={card.enabled}
              disabled={busy}
              onChange={() => onToggle(card)}
              inputProps={{ 'aria-label': `Switch ${title} ${card.enabled ? 'off' : 'on'}` }}
            />
          </Stack>
        </Stack>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
          {summary(card)}
        </Typography>
        {warning && (
          <Alert severity="warning" sx={{ mb: 1 }}>
            {warning}
          </Alert>
        )}
        {!card.enabled && card.blocked_reason && (
          <Typography variant="body2" color="warning.main" sx={{ mb: 1 }}>
            {`! ${card.blocked_reason}`}
          </Typography>
        )}
        {error && (
          <Alert severity="error" sx={{ mb: 1 }} role="alert">
            {error}
          </Alert>
        )}
        <Stack direction="row" flexWrap="wrap" sx={{ mb: 1, columnGap: 3 }}>
          <Typography variant="body2">{`Offer: ${card.offer_name || 'none'}`}</Typography>
          <Typography variant="body2">{`Daily limit: ${separateNum(card.daily_limit, ',', '')}`}</Typography>
          <Typography variant="body2">
            {`${separateNum(card.matching, ',', '')} match now`}
          </Typography>
        </Stack>
        {card.offer_id != null && !card.offer_has_end && (
          <Typography variant="caption" color="text.secondary" display="block">
            This offer gives codes no end. Consider an end date or a validity in days.
          </Typography>
        )}
        {periods.map(([label, results]) => (
          <Typography key={label} variant="body2">
            <strong>{`${label}: `}</strong>
            {resultsLine(results)}
          </Typography>
        ))}
        {card.kind === 'renew_early' && (
          <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.5 }}>
            Some of these customers would have renewed without a discount.
          </Typography>
        )}
        <Box sx={{ mt: 1.5, textAlign: 'right' }}>
          <Button onClick={() => onEdit(card)} aria-label={`Edit ${title}`}>
            Edit
          </Button>
        </Box>
      </CardContent>
    </Card>
  );
};

const AutoMessages = () => {
  const [data, setData] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [offers, setOffers] = useState([]);
  const [editing, setEditing] = useState(null);
  const [confirming, setConfirming] = useState(null);
  const [busy, setBusy] = useState(null);
  const [errors, setErrors] = useState({});

  const load = useCallback(() => {
    setLoadError('');
    return getAutoMessages()
      .then(setData)
      .catch((err) => setLoadError(errorDetail(err, 'Could not load the automatic messages')));
  }, []);

  useEffect(() => {
    load();
    HttpService()
      .get(`${api.discounts}/usable`)
      .then(({ data: body }) => setOffers(body.discounts.filter((o) => o.kind === 'personal')))
      .catch(() => Notification.danger('Could not load discount offers'));
  }, [load]);

  // The switch only follows the server: a refusal leaves it as it was, with the reason shown.
  const setEnabled = (card, enabled) => {
    setBusy(card.kind);
    setErrors((old) => ({ ...old, [card.kind]: '' }));
    return saveAutoMessage(card.kind, settingsPayload(card, enabled))
      .then(() => load())
      .catch((err) =>
        setErrors((old) => ({ ...old, [card.kind]: errorDetail(err, 'Could not save') }))
      )
      .finally(() => {
        setBusy(null);
        setConfirming(null);
      });
  };

  const toggle = (card) => (card.enabled ? setEnabled(card, false) : setConfirming(card));

  if (!data) {
    return loadError ? (
      <Stack spacing={2} alignItems="flex-start">
        <Alert severity="error">{loadError}</Alert>
        <Button variant="outlined" onClick={load}>
          Try again
        </Button>
      </Stack>
    ) : (
      <Box sx={{ textAlign: 'center', py: 6 }}>
        <CircularProgress aria-label="Loading" />
      </Box>
    );
  }

  return (
    <Stack spacing={2}>
      <Typography variant="h4" component="h1">
        Auto Messages
      </Typography>
      {!data.jobs_enabled && (
        <Alert severity="warning">
          The notification jobs are switched off on the server, so no automatic message is sent.
        </Alert>
      )}
      {data.messages.map((card) => (
        <MessageCard
          key={card.kind}
          card={card}
          busy={busy === card.kind}
          error={errors[card.kind]}
          onToggle={toggle}
          onEdit={setEditing}
        />
      ))}
      {editing && (
        <EditDialog
          card={editing}
          offers={offers}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setErrors((old) => ({ ...old, [editing.kind]: '' }));
            setEditing(null);
            load();
          }}
        />
      )}
      {confirming && (
        <Dialog open onClose={() => setConfirming(null)}>
          <DialogTitle>{`Switch on "${KINDS[confirming.kind].title}"?`}</DialogTitle>
          <DialogContent>
            <DialogContentText>
              {confirmText(
                confirming.matching,
                confirming.daily_limit,
                confirming.offer_has_customer_rules
              )}
            </DialogContentText>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setConfirming(null)}>Cancel</Button>
            <LoadingButton
              variant="contained"
              loading={busy === confirming.kind}
              onClick={() => setEnabled(confirming, true)}
            >
              Switch on
            </LoadingButton>
          </DialogActions>
        </Dialog>
      )}
    </Stack>
  );
};

export default AutoMessages;
