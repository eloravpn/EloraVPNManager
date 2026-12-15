import { useEffect, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Grid,
  MenuItem,
  Stack,
  TextField,
  Typography
} from '@mui/material';
import { LoadingButton } from '@mui/lab';
import Notification from 'components/toast';
import { saveAutoMessage, testAutoMessage } from 'services/autoMessageService';
import { errorDetail } from '../campaigns/campaignFormat';
import Editor from '../campaigns/new/Editor';
import Preview from '../campaigns/new/Preview';
import {
  KINDS,
  messageLength,
  messageProblems,
  sampleText,
  settingsProblems
} from './autoMessageFormat';

const RENEW_LABEL = '🔄 تمدید با کد تخفیف';
const USE_LABEL = '🎟 استفاده از کد تخفیف';

const toNumber = (value) => (value === '' ? NaN : Number(value));

// `offers`: personal offers that can still be chosen. The message the server
// refuses stays on screen with its reason; nothing typed is lost.
const EditDialog = ({ card, offers, onClose, onSaved }) => {
  const kind = card.kind;
  const title = KINDS[kind].title;
  const areaRef = useRef(null);
  const [offerId, setOfferId] = useState(card.offer_id ?? '');
  const [days, setDays] = useState(String(card.days));
  const [repeatDays, setRepeatDays] = useState(String(card.repeat_days ?? 90));
  const [limit, setLimit] = useState(String(card.daily_limit));
  const [message, setMessage] = useState(card.message);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [serverError, setServerError] = useState('');

  useEffect(() => setServerError(''), [offerId, days, repeatDays, limit, message]);

  const values = {
    days: toNumber(days),
    repeat_days: kind === 'win_back' ? toNumber(repeatDays) : null,
    daily_limit: toNumber(limit)
  };
  const problems = [...settingsProblems(kind, values), ...messageProblems(kind, message)];
  const length = messageLength(message);
  const chosenListed = offers.some((o) => o.id === offerId);
  const keepsOldOffer = card.offer_id != null && offerId === card.offer_id && !chosenListed;

  const payload = () => ({
    enabled: card.enabled,
    offer_id: offerId === '' ? null : offerId,
    days: values.days,
    repeat_days: values.repeat_days,
    daily_limit: values.daily_limit,
    message
  });

  const save = () => {
    setSaving(true);
    saveAutoMessage(kind, payload())
      .then(() => {
        Notification.success('Saved');
        onSaved();
      })
      .catch((err) => setServerError(errorDetail(err, 'Could not save')))
      .finally(() => setSaving(false));
  };

  const sendTest = () => {
    setTesting(true);
    testAutoMessage(kind, { message, offer_id: offerId === '' ? null : offerId })
      .then((result) => {
        if (result.ok) Notification.success('Test message sent to you');
        else setServerError(result.error || 'The test message was not sent');
      })
      .catch((err) => setServerError(errorDetail(err, 'Could not send the test message')))
      .finally(() => setTesting(false));
  };

  const previewDays = Number.isInteger(values.days) ? Math.max(values.days, 1) : card.days;

  return (
    <Dialog open onClose={saving ? undefined : onClose} fullWidth maxWidth="md">
      <DialogTitle>{`Edit "${title}"`}</DialogTitle>
      <DialogContent>
        <Grid container spacing={3} sx={{ pt: 1 }}>
          <Grid item xs={12} md={7}>
            <Stack spacing={2}>
              <TextField
                select
                label="Offer"
                value={offerId}
                onChange={(e) => setOfferId(e.target.value)}
                helperText={
                  offers.length === 0
                    ? 'No personal offer can be used right now. Create or resume one under Discount Codes.'
                    : 'Each customer gets their own code from this offer.'
                }
                fullWidth
              >
                <MenuItem value="">None</MenuItem>
                {keepsOldOffer && (
                  <MenuItem
                    value={card.offer_id}
                  >{`${card.offer_name} (no longer available)`}</MenuItem>
                )}
                {offers.map((offer) => (
                  <MenuItem key={offer.id} value={offer.id}>
                    {offer.name}
                  </MenuItem>
                ))}
              </TextField>
              <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
                <TextField
                  label="Days"
                  type="number"
                  value={days}
                  onChange={(e) => setDays(e.target.value)}
                  helperText="The count of matching customers updates after you save"
                  fullWidth
                />
                {kind === 'win_back' && (
                  <TextField
                    label="Repeat after days"
                    type="number"
                    value={repeatDays}
                    onChange={(e) => setRepeatDays(e.target.value)}
                    fullWidth
                  />
                )}
                <TextField
                  label="Daily limit"
                  type="number"
                  value={limit}
                  onChange={(e) => setLimit(e.target.value)}
                  fullWidth
                />
              </Stack>
              <Editor
                message={message}
                onMessageChange={setMessage}
                length={length.visible}
                limit={length.limit}
                areaRef={areaRef}
                hidePhoto
                extraTokens={
                  KINDS[kind].renewOnly
                    ? ['{discount_code}', '{service_name}', '{days_left}']
                    : ['{discount_code}']
                }
              />
              {problems.map((problem) => (
                <Typography key={problem} variant="caption" color="error">
                  {problem}
                </Typography>
              ))}
              {serverError && (
                <Alert severity="error" role="alert">
                  {serverError}
                </Alert>
              )}
            </Stack>
          </Grid>
          <Grid item xs={12} md={5}>
            <Preview
              message={sampleText(kind, message, previewDays)}
              photoUrl=""
              rows={[[{ text: KINDS[kind].renewOnly ? RENEW_LABEL : USE_LABEL }]]}
              withName
            />
          </Grid>
        </Grid>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={saving}>
          Cancel
        </Button>
        <LoadingButton
          onClick={sendTest}
          loading={testing}
          disabled={saving || problems.length > 0}
          aria-label={`Send test of ${title} to me`}
        >
          Send test to me
        </LoadingButton>
        <LoadingButton
          variant="contained"
          onClick={save}
          loading={saving}
          disabled={problems.length > 0}
          aria-label={`Save ${title}`}
        >
          Save
        </LoadingButton>
      </DialogActions>
    </Dialog>
  );
};

export default EditDialog;
