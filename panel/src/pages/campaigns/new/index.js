import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Formik } from 'formik';
import * as Yup from 'yup';
import { LoadingButton } from '@mui/lab';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  FormControlLabel,
  Grid,
  MenuItem,
  Stack,
  Switch,
  TextField,
  Typography,
  useMediaQuery
} from '@mui/material';
import { useTheme } from '@mui/material/styles';
import Tabs from 'components/tabs';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import Notification from 'components/toast';
import { getAllServices } from 'services/servicesService';
import { separateNum } from 'utils';
import { SEGMENTS, limitFor, segmentLabel } from '../campaignFormat';
import { visibleLength } from '../telegramHtml';
import { keyboardToRows, rowsError, rowsToKeyboard } from '../keyboardBuilder';
import ButtonBuilder from './ButtonBuilder';
import Editor from './Editor';
import Preview from './Preview';
import SendConfirm from './SendConfirm';

const PLACEHOLDER = '{first_name}';
const COUNT_DEBOUNCE_MS = 400;

const countPlaceholders = (text) => text.split(PLACEHOLDER).length - 1;

const needsDays = (segment) => Boolean(SEGMENTS.find((s) => s.id === segment)?.needsDays);

// Duplicate prefills from the list row passed in location state.
const initialValuesFrom = (from) => {
  if (!from) {
    return { name: '', segment: 'all', segment_days: 7, message: '', photo_url: '', rows: [] };
  }
  return {
    name: `${from.name} (copy)`,
    segment: from.segment,
    segment_days: from.segment_days ?? 7,
    message: from.message,
    photo_url: from.photo_url || '',
    rows: keyboardToRows(from.keyboard)
  };
};

const schema = Yup.object({
  name: Yup.string().trim().required('Give the campaign a name'),
  segment: Yup.string().required(),
  segment_days: Yup.number()
    .nullable()
    .when('segment', {
      is: (segment) => needsDays(segment),
      then: (s) => s.required('Enter a number of days').integer().min(1).max(365),
      otherwise: (s) => s.nullable()
    }),
  message: Yup.string()
    .required('Write a message')
    .test('limit', 'Message is too long for Telegram', function (value) {
      const hasPhoto = Boolean(this.parent.photo_url);
      const placeholders = countPlaceholders(value || '');
      return visibleLength(value || '') <= limitFor({ hasPhoto, placeholders });
    }),
  photo_url: Yup.string().test(
    'url',
    'Photo must be an http:// or https:// link',
    (value) => !value || /^https?:\/\//.test(value)
  ),
  rows: Yup.array().test(
    'rows',
    'Fix the buttons marked above',
    (rows) => rowsError(rows || []) === null
  )
});

const Composer = () => {
  const location = useLocation();
  const [initial] = useState(() => initialValuesFrom(location.state?.from));

  // Sending goes through the confirm dialog, so Formik's own submit is unused.
  return (
    <Formik initialValues={initial} validationSchema={schema} onSubmit={() => {}}>
      {(formik) => <ComposerBody formik={formik} initial={initial} />}
    </Formik>
  );
};

const ComposerBody = ({ formik, initial }) => {
  const navigate = useNavigate();
  const submittedRef = useRef(false);
  const theme = useTheme();
  const narrow = useMediaQuery(theme.breakpoints.down('md'));
  const confirmRef = useRef(null);
  const countSeq = useRef(0);

  const { values, setFieldValue, errors, touched, setTouched, validateForm } = formik;
  const { segment, segment_days: days, message, photo_url: photoUrl, rows } = values;

  const [tab, setTab] = useState('write');
  const [withName, setWithName] = useState(true);
  const [services, setServices] = useState([]);
  const [servicesLoading, setServicesLoading] = useState(true);
  const [count, setCount] = useState({ status: 'idle', value: null });
  const [testing, setTesting] = useState(false);
  const [testError, setTestError] = useState(null);
  const [testedSnapshot, setTestedSnapshot] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  const snapshot = JSON.stringify({ message, photo_url: photoUrl, rows });
  const notTested = testedSnapshot !== snapshot;
  const dirty = !submittedRef.current && JSON.stringify(values) !== JSON.stringify(initial);

  // Services for the buy-service button; only enabled ones, sorted by name.
  useEffect(() => {
    getAllServices({ sort: '-name' })
      .then((list) =>
        setServices(
          (list || [])
            .filter((s) => s.enable)
            .map((s) => ({
              id: s.id,
              label: `${s.name}, ${separateNum(s.price - (s.discount || 0), ',', '')}`
            }))
        )
      )
      .catch(() => Notification.danger('Could not load services'))
      .finally(() => setServicesLoading(false));
  }, []);

  // Recipient count, debounced so typing days doesn't fire a request per key.
  // The sequence number drops answers from requests that were overtaken.
  useEffect(() => {
    const seq = ++countSeq.current;
    if (needsDays(segment) && !(Number(days) >= 1 && Number(days) <= 365)) {
      setCount({ status: 'idle', value: null });
      return undefined;
    }
    setCount({ status: 'loading', value: null });
    const timer = setTimeout(() => loadCount(seq), COUNT_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [segment, days]);

  const requestCount = () =>
    HttpService()
      .post(`${api.campaigns}/preview_count`, {
        segment,
        segment_days: needsDays(segment) ? Number(days) : null
      })
      .then(({ data }) => data.count);

  const loadCount = (seq) =>
    requestCount()
      .then((value) => {
        if (seq === countSeq.current) setCount({ status: 'ready', value });
      })
      .catch(() => {
        if (seq === countSeq.current) setCount({ status: 'error', value: null });
      });

  const sendTest = () => {
    setTesting(true);
    setTestError(null);
    HttpService()
      .post(`${api.campaigns}/test_send`, {
        message,
        keyboard: rowsToKeyboard(rows),
        photo_url: photoUrl || null
      })
      .then(({ data }) => {
        if (data.ok) {
          setTestedSnapshot(snapshot);
          Notification.success('Test sent to your Telegram');
        } else {
          setTestError(data.error || 'Test send failed');
        }
      })
      .catch((err) => {
        setTestError(err?.response?.data?.detail || 'Test send failed');
      })
      .finally(() => setTesting(false));
  };

  // Validate first, then open the confirm dialog with the recipient count.
  const openConfirm = async () => {
    const found = await validateForm();
    if (Object.keys(found).length) {
      setTouched({ name: true, segment_days: true, message: true, photo_url: true, rows: true });
      return;
    }
    confirmRef.current?.open();
  };

  const submitCampaign = async () => {
    setSubmitting(true);
    try {
      await HttpService().post(api.campaigns, {
        name: values.name.trim(),
        segment,
        segment_days: needsDays(segment) ? Number(days) : null,
        message,
        keyboard: rowsToKeyboard(rows),
        photo_url: photoUrl || null
      });
      submittedRef.current = true;
      Notification.success('Campaign started');
      confirmRef.current?.close();
      navigate('/campaigns');
    } catch (err) {
      Http.error(err);
    } finally {
      setSubmitting(false);
    }
  };

  // shortcut: this only guards tab close and reload. BrowserRouter can't block
  // sidebar navigation; switch to a data router and useBlocker to cover that.
  useEffect(() => {
    if (!dirty) return undefined;
    const warn = (event) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const countChip = () => {
    if (count.status === 'loading') return <Chip size="small" label="Counting…" />;
    if (count.status === 'error') {
      return (
        <Chip
          size="small"
          color="error"
          label="Could not count"
          onClick={() => {
            const seq = ++countSeq.current;
            setCount({ status: 'loading', value: null });
            loadCount(seq);
          }}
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

  const writeColumn = (
    <Stack spacing={3}>
      <Card variant="outlined">
        <CardContent>
          <Stack spacing={2}>
            <TextField
              label="Campaign name"
              name="name"
              value={values.name}
              onChange={(e) => setFieldValue('name', e.target.value)}
              error={Boolean(touched.name && errors.name)}
              helperText={touched.name && errors.name}
              fullWidth
            />
            <Stack direction="row" spacing={2} alignItems="flex-start" flexWrap="wrap">
              <TextField
                select
                label="Audience"
                value={segment}
                onChange={(e) => setFieldValue('segment', e.target.value)}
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
                  value={days ?? ''}
                  onChange={(e) => setFieldValue('segment_days', e.target.value)}
                  error={Boolean(touched.segment_days && errors.segment_days)}
                  helperText={touched.segment_days && errors.segment_days}
                  inputProps={{ min: 1, max: 365 }}
                  sx={{ flex: '1 1 120px' }}
                />
              )}
            </Stack>
            <Stack direction="row" alignItems="center" spacing={1}>
              {countChip()}
            </Stack>
          </Stack>
        </CardContent>
      </Card>

      <Card variant="outlined">
        <CardContent>
          <Editor
            message={message}
            onMessageChange={(text) => setFieldValue('message', text)}
            length={visibleLength(message)}
            limit={limitFor({
              hasPhoto: Boolean(photoUrl),
              placeholders: countPlaceholders(message)
            })}
            photoUrl={photoUrl}
            onPhotoUrlChange={(url) => setFieldValue('photo_url', url)}
            photoError={touched.photo_url && errors.photo_url}
          />
          {touched.message && errors.message && (
            <Alert severity="error" sx={{ mt: 2 }}>
              {errors.message}
            </Alert>
          )}
        </CardContent>
      </Card>

      <Card variant="outlined">
        <CardContent>
          <ButtonBuilder
            rows={rows}
            onChange={(next) => setFieldValue('rows', next)}
            services={services}
            servicesLoading={servicesLoading}
          />
          {touched.rows && errors.rows && (
            <Alert severity="error" sx={{ mt: 2 }}>
              {errors.rows}
            </Alert>
          )}
        </CardContent>
      </Card>
    </Stack>
  );

  const previewColumn = (
    <Stack spacing={2}>
      <FormControlLabel
        control={<Switch checked={withName} onChange={(e) => setWithName(e.target.checked)} />}
        label="Show a sample first name"
      />
      <Preview message={message} photoUrl={photoUrl} rows={rows} withName={withName} />
    </Stack>
  );

  return (
    <Stack spacing={3} sx={{ p: { xs: 1, md: 2 } }}>
      <Typography variant="h5">New campaign</Typography>
      {narrow && (
        <Tabs
          name="composer"
          value={tab}
          tabs={[
            { name: 'Write', id: 'write' },
            { name: 'Preview', id: 'preview' }
          ]}
          onChange={(_, value) => setTab(value)}
        />
      )}
      <Box>
        <Grid container spacing={3}>
          {(!narrow || tab === 'write') && (
            <Grid item xs={12} md={7}>
              {writeColumn}
            </Grid>
          )}
          {(!narrow || tab === 'preview') && (
            <Grid item xs={12} md={5}>
              {previewColumn}
            </Grid>
          )}
        </Grid>

        <Stack
          direction="row"
          spacing={2}
          alignItems="center"
          justifyContent="flex-end"
          flexWrap="wrap"
          sx={{ mt: 3 }}
        >
          {testError && (
            <Alert severity="error" sx={{ flex: 1 }}>
              {testError}
            </Alert>
          )}
          {!notTested && testedSnapshot && <Chip size="small" color="success" label="Tested" />}
          {notTested && testedSnapshot && (
            <Chip size="small" variant="outlined" label="Not tested since last change" />
          )}
          <LoadingButton
            variant="outlined"
            loading={testing}
            disabled={!message.trim() || testing}
            onClick={sendTest}
          >
            Send test to me
          </LoadingButton>
          <Button variant="contained" disabled={submitting} onClick={openConfirm}>
            Send campaign
          </Button>
        </Stack>
      </Box>

      <SendConfirm
        ref={confirmRef}
        segment={segment}
        segmentDays={days}
        fetchCount={requestCount}
        onConfirm={submitCampaign}
        submitting={submitting}
      />
    </Stack>
  );
};

export default Composer;
