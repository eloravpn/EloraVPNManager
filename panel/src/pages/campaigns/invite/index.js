import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { LoadingButton } from '@mui/lab';
import {
  Alert,
  Button,
  Card,
  CardContent,
  Chip,
  MenuItem,
  Stack,
  TextField,
  Typography
} from '@mui/material';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import Notification from 'components/toast';
import useMe from 'hooks/useMe';
import { getInviteBotName, getInviteText } from 'services/referralService';
import { separateNum } from 'utils';
import { SEGMENTS, segmentLabel, errorDetail } from '../campaignFormat';
import Preview from '../new/Preview';
import SendConfirm from '../new/SendConfirm';
import { sampleInviteLink, sampleShareUrl } from './inviteFormat';

const COUNT_DEBOUNCE_MS = 400;

const needsDays = (segment) => Boolean(SEGMENTS.find((s) => s.id === segment)?.needsDays);
const daysValid = (days) => Number(days) >= 1 && Number(days) <= 365;

const countRecipients = (segment, days) =>
  HttpService()
    .post(`${api.campaigns}/preview_count`, {
      segment,
      segment_days: needsDays(segment) ? Number(days) : null
    })
    .then(({ data }) => data.count);

const InviteCampaign = () => {
  const navigate = useNavigate();
  const isOwner = useMe().role === 'owner';
  const confirmRef = useRef(null);
  const countSeq = useRef(0);

  const [settings, setSettings] = useState({ status: 'loading', data: null });
  const [segment, setSegment] = useState('active');
  const [days, setDays] = useState(7);
  const [count, setCount] = useState({ status: 'idle', value: null });
  const [retryCount, setRetryCount] = useState(0);
  const [testing, setTesting] = useState(false);
  const [testError, setTestError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  const loadSettings = useCallback(() => {
    setSettings({ status: 'loading', data: null });
    Promise.all([getInviteText(), getInviteBotName()])
      .then(([data, botName]) => setSettings({ status: 'ready', data: { ...data, botName } }))
      .catch((err) => {
        Http.error(err);
        setSettings({ status: 'error', data: null });
      });
  }, []);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  // Recipient count, debounced; the sequence number drops answers from overtaken requests.
  useEffect(() => {
    const seq = ++countSeq.current;
    if (needsDays(segment) && !daysValid(days)) {
      setCount({ status: 'idle', value: null });
      return undefined;
    }
    setCount({ status: 'loading', value: null });
    const timer = setTimeout(() => {
      countRecipients(segment, days)
        .then((value) => {
          if (seq === countSeq.current) setCount({ status: 'ready', value });
        })
        .catch(() => {
          if (seq === countSeq.current) setCount({ status: 'error', value: null });
        });
    }, COUNT_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [segment, days, retryCount]);

  const data = settings.data;
  const sampleLink = sampleInviteLink(data?.botName);
  const message = data ? data.invite_message.split('{invite_link}').join(sampleLink) : '';
  // One row, one url button: the same share link each customer gets, with a sample link.
  const keyboard = data
    ? [[{ text: data.button_label, url: sampleShareUrl(sampleLink, data.share_text) }]]
    : [];
  const hasBot = Boolean(data?.botName);
  const canSend = hasBot && (!needsDays(segment) || daysValid(days));

  const sendTest = () => {
    setTesting(true);
    setTestError(null);
    HttpService()
      .post(`${api.campaigns}/test_send`, { message, keyboard, photo_url: null })
      .then(({ data: res }) => {
        if (res.ok) {
          Notification.success('Test sent to your Telegram');
        } else {
          setTestError(res.error || 'Test send failed');
        }
      })
      .catch((err) => {
        setTestError(errorDetail(err, 'Test send failed'));
      })
      .finally(() => setTesting(false));
  };

  const submitCampaign = () => {
    setSubmitting(true);
    HttpService()
      .post(api.campaignInvite, {
        segment,
        segment_days: needsDays(segment) ? Number(days) : null
      })
      .then(() => {
        Notification.success('Invite campaign started');
        confirmRef.current?.close();
        navigate('/campaigns');
      })
      .catch((err) => {
        Http.error(err);
      })
      .finally(() => setSubmitting(false));
  };

  const countChip = () => {
    if (count.status === 'loading') return <Chip size="small" label="Counting…" />;
    if (count.status === 'error') {
      return (
        <Chip
          size="small"
          color="error"
          label="Could not count. Retry"
          onClick={() => setRetryCount((n) => n + 1)}
        />
      );
    }
    if (count.status === 'ready') {
      const label =
        count.value === 0 ? 'No users match' : `${separateNum(count.value, ',', '')} users`;
      return <Chip size="small" color={count.value === 0 ? 'warning' : 'primary'} label={label} />;
    }
    return null;
  };

  return (
    <Stack spacing={3} sx={{ p: { xs: 1, md: 2 }, maxWidth: 720 }}>
      <Typography variant="h4" component="h1">
        Invite friends campaign
      </Typography>
      <Typography variant="body2" color="text.secondary">
        Each customer gets their own invite link and a share button. Sending this campaign starts
        the invite message for the audience below.
      </Typography>

      {settings.status === 'loading' && <Typography variant="body2">Loading settings…</Typography>}
      {settings.status === 'error' && (
        <Alert
          severity="error"
          action={
            <Button size="small" onClick={loadSettings}>
              Retry
            </Button>
          }
        >
          Could not load the invite settings.
        </Alert>
      )}

      {data && (
        <>
          {!hasBot && (
            <Alert severity="warning">
              The bot username is missing or invalid. Set it in Settings, Telegram, before sending.
            </Alert>
          )}
          <Card variant="outlined">
            <CardContent>
              <Stack spacing={2}>
                <Stack direction="row" spacing={2} alignItems="flex-start" flexWrap="wrap">
                  <TextField
                    select
                    label="Audience"
                    value={segment}
                    onChange={(e) => setSegment(e.target.value)}
                    sx={{ flex: '2 1 260px' }}
                  >
                    {SEGMENTS.map((s) => (
                      <MenuItem key={s.id} value={s.id}>
                        {segmentLabel(s.id, days)}
                      </MenuItem>
                    ))}
                  </TextField>
                  {needsDays(segment) && (
                    <TextField
                      type="number"
                      label="Days"
                      value={days}
                      onChange={(e) => setDays(e.target.value)}
                      error={!daysValid(days)}
                      helperText={!daysValid(days) ? 'Enter 1 to 365' : ''}
                      inputProps={{ min: 1, max: 365 }}
                      sx={{ flex: '1 1 120px' }}
                    />
                  )}
                </Stack>
                <Stack direction="row" alignItems="center" spacing={1} role="status">
                  {countChip()}
                </Stack>
              </Stack>
            </CardContent>
          </Card>

          <Card variant="outlined">
            <CardContent>
              <Stack spacing={2}>
                <Typography variant="subtitle1" component="h2">
                  Message preview
                </Typography>
                <Preview message={message} photoUrl={null} rows={keyboard} withName />
                <Alert severity="info">
                  This is the stored invite message. Each customer sees their own link in place of
                  the sample link above.
                </Alert>
                {isOwner && (
                  <Button
                    variant="text"
                    sx={{ alignSelf: 'flex-start' }}
                    onClick={() => navigate('/settings', { state: { tab: 'invite' } })}
                  >
                    Edit message and rewards
                  </Button>
                )}
              </Stack>
            </CardContent>
          </Card>

          <Stack
            direction="row"
            spacing={2}
            alignItems="center"
            justifyContent="flex-end"
            flexWrap="wrap"
          >
            {testError && (
              <Alert severity="error" sx={{ flex: 1 }}>
                {testError}
              </Alert>
            )}
            <LoadingButton
              variant="outlined"
              loading={testing}
              disabled={testing || !hasBot}
              onClick={sendTest}
            >
              Send test to me
            </LoadingButton>
            <Button
              variant="contained"
              disabled={!canSend || submitting}
              onClick={() => confirmRef.current?.open()}
            >
              Send
            </Button>
          </Stack>
        </>
      )}

      <SendConfirm
        ref={confirmRef}
        segment={segment}
        segmentDays={days}
        fetchCount={() => countRecipients(segment, days)}
        onConfirm={submitCampaign}
        submitting={submitting}
      />
    </Stack>
  );
};

export default InviteCampaign;
