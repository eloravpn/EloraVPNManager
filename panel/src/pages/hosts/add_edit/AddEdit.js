import { memo, useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Box, DialogActions, Grid, Typography } from '@mui/material';
import { Form, FormikProvider, useFormik } from 'formik';
import { omit, pick, upperFirst } from 'lodash';
import * as yup from 'yup';
import TextField from 'components/formik/textfield';
import Select from 'components/formik/select';
import Radio from 'components/formik/radio';
import Switch from 'components/formik/switch';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';
import Button from 'components/button';
import Loading from 'components/loading';
import Notification from 'components/toast';
import useHostZones from 'hooks/useHostZones';
import { Danger } from 'pages/components/alert';
import { separateNum } from 'utils';
import Steps, { runCheck } from '../check/Steps';
import { ELORA_ONLY } from 'pages/inbounds/ConfirmRequest';
import { FLOW_CHANGES } from 'pages/inbounds/add_edit/AddEdit';
import Picker, { changesOf, savedRow, withFound } from './Picker';

const PORT_RANGE = 'Port must be a whole number between 1 and 65535';
const ADDRESS = {
  // the server has the exact rules; an IPv6 address has two colons or more
  pattern: /^\s*([^\s/:@]+|\[?[\da-f]*:[\da-f]*:[\da-f:.]*\]?)\s*$/i,
  options: {
    message: 'Enter a host name or an IP address, without scheme or port',
    excludeEmptyString: true
  }
};
const ZONE = 'Choose a zone';

const API_TOKEN = 'api_token'; // the username that marks a token
const signIns = [
  { id: 'password', name: 'Username and password' },
  { id: 'token', name: 'API token' }
];
// the server knows both, in any letter case
const signInOf = ({ username }) =>
  [API_TOKEN, 'bearer'].includes((username ?? '').trim().toLowerCase()) ? 'token' : 'password';

const schemaFor = (host) =>
  yup.object({
    name: yup.string().max(128).required().label('Name'),
    port: yup
      .number()
      .typeError(PORT_RANGE)
      .integer(PORT_RANGE)
      .min(1, PORT_RANGE)
      .max(65535, PORT_RANGE)
      .required('Port is required'),
    host_zone_id: yup.number().typeError(ZONE).required(ZONE),
    username: yup.string().max(34).label('Username'),
    // a saved one is of no use for the other way to sign in
    password: yup
      .string()
      .max(128)
      .label('Password')
      .when('sign_in', (signIn, schema) =>
        host.id && signIn === signInOf(host)
          ? schema
          : schema.required(signIn === 'token' ? 'Enter the API token' : 'Enter the password')
      ),
    // blank: the server stores the domain
    ip: yup
      .string()
      .matches(
        /^(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$/,
        { message: 'Is not in correct IP Address', excludeEmptyString: true }
      ),
    domain: yup
      .string()
      .matches(ADDRESS.pattern, ADDRESS.options)
      .required()
      .label('Panel address'),
    link_address: yup.string().matches(ADDRESS.pattern, ADDRESS.options)
  });

// what a connection check needs; the other fields may still be empty
const CHECK_FIELDS = ['domain', 'port', 'username', 'password'];

const newHost = {
  name: '',
  domain: '',
  port: '',
  username: '',
  password: '',
  ip: '',
  link_address: '',
  api_path: '/panel/api',
  enable: true,
  master: true,
  type: 'X-UI-MHSANAEI',
  host_zone_id: ''
};

// the form's own fields; a blank password keeps the saved one
const formOf = (host) => {
  if (!host.id && !host.copy_of) return { ...newHost, sign_in: 'password' };
  const token = signInOf(host) === 'token';
  return {
    ...pick(host, ['id', 'type', 'host_zone_id']),
    // old rows may hold null, and the server leaves out an ip that is the domain
    name: host.name ?? '',
    domain: host.domain ?? '',
    ip: host.ip ?? '',
    link_address: host.link_address ?? '',
    api_path: host.api_path ?? '',
    port: host.port ?? '',
    master: Boolean(host.master),
    enable: Boolean(host.enable),
    username: token ? '' : host.username ?? '',
    password: '',
    sign_in: signInOf(host),
    ...(host.copy_of && {
      name: `${host.name ?? ''} copy`.trim(),
      domain: '',
      ip: '',
      link_address: '',
      enable: false
    })
  };
};

const requestOf = (values) => ({
  ...omit(values, 'sign_in'),
  username: values.sign_in === 'token' ? API_TOKEN : values.username
});

// an answer of x-ui is only good for the connection it came from
const SERVER = ['domain', 'port', 'api_path'];
const CONNECTION = [...SERVER, 'master', 'sign_in', 'username', 'password'];
const connectionOf = (values, names = CONNECTION) =>
  JSON.stringify(names.map((name) => String(values[name])));

const passwordHelp = (host, signIn) => {
  if (!host.id || signIn !== signInOf(host)) return null;
  const secret = signIn === 'token' ? 'API token' : 'password';
  return host.has_password ? `Leave empty to keep the saved ${secret}` : `No ${secret} saved`;
};

const count = (number, noun) => `${separateNum(number, ',', '')} ${noun}${number === 1 ? '' : 's'}`;

const Title = ({ children }) => (
  <Typography variant="h6" component="h3" mt={3} mb={2}>
    {children}
  </Typography>
);

/** A new host, a saved one (`initial.id`), or a copy (`initial.copy_of`: id of the source). */
const AddEdit = ({ refrence, initial, createRow, editRow }) => {
  const [host] = useState(initial || {});
  const [schema] = useState(() => schemaFor(host));
  const sourceId = host.id ?? host.copy_of;

  const { getHostZones, hostZones, isLoading } = useHostZones();
  const [accounts, setAccounts] = useState({}); // active ones, by zone
  const [sources, setSources] = useState(sourceId ? null : []); // null: loading, false: failed
  const [rows, setRows] = useState([]);
  const [check, setCheck] = useState({});
  const [showErrors, setShowErrors] = useState(false);
  const [question, setQuestion] = useState({});
  const [isSaving, setIsSaving] = useState(false);
  const confirmRef = useRef();
  const isOpen = useRef();
  const saving = useRef(false); // a double click comes before the button is off
  const listedFrom = useRef(); // the server of the rows
  const formRef = useRef();
  const [attempts, setAttempts] = useState(0);

  const formik = useFormik({
    initialValues: formOf(host),
    validationSchema: schema,
    onSubmit: (values) => handleSubmit(values)
  });
  const { values } = formik;
  const zoneId = values.host_zone_id;
  const latest = useRef();
  latest.current = values;

  useEffect(() => {
    isOpen.current = true;
    return () => {
      isOpen.current = false;
    };
  }, []);

  useEffect(() => {
    getHostZones();
  }, [getHostZones]);

  useEffect(() => {
    if (!zoneId) return;
    HttpService()
      .get(`${api.hostZones}/${zoneId}/active-accounts`, { quiet: true })
      .then(({ data }) => setAccounts((all) => ({ ...all, [zoneId]: data.total })))
      .catch(() => {}); // the texts do without the number
  }, [zoneId]);

  // on a phone the wrong field may be far from the button
  useEffect(() => {
    const wrong = attempts && formRef.current?.querySelector('[aria-invalid="true"]');
    if (!wrong) return;
    // a Select marks its hidden input
    (wrong.parentElement.querySelector('[role="combobox"]') ?? wrong).focus();
  }, [attempts]);

  const loadSources = useCallback(() => {
    if (!sourceId) return;
    setSources(null);
    HttpService()
      .get(api.inbounds, { params: { host_id: sourceId } })
      .then(({ data }) => {
        setSources(data.inbounds);
        if (host.id) setRows(data.inbounds.map(savedRow));
      })
      .catch(() => setSources(false));
  }, [sourceId, host.id]);
  useEffect(loadSources, [loadSources]);

  const changeRow = useCallback(
    (key, change) =>
      setRows((all) =>
        all.map((row) => (row.key === key ? { ...row, ...change, touched: true } : row))
      ),
    []
  );

  const isConnected = check.connection === connectionOf(values);

  const connect = async () => {
    const errors = await formik.validateForm();
    const invalid = CHECK_FIELDS.filter((name) => errors[name]);
    if (invalid.length) {
      formik.setTouched({
        ...formik.touched,
        ...Object.fromEntries(invalid.map((name) => [name, true]))
      });
      return;
    }
    const hostName = values.name || values.domain;
    setCheck({ hostName, loading: true });
    const { steps, error, inbounds } = await runCheck(
      `${api.middleware}/hosts/test-connection`,
      requestOf(values)
    );
    if (connectionOf(latest.current) !== connectionOf(values)) {
      setCheck({ hostName, error: 'The connection changed during the check. Connect again.' });
      return;
    }
    // a check that failed has an empty list too
    const listed = steps?.some(
      ({ key, status }) => key === 'inbounds' && ['ok', 'warn'].includes(status)
    );
    if (listed) {
      const server = connectionOf(values, SERVER);
      const isSame = listedFrom.current === server;
      listedFrom.current = server;
      setRows((all) =>
        withFound(isSame ? all : all.filter(({ id }) => id), inbounds, host.copy_of ? sources : [])
      );
    }
    setCheck({ hostName, steps, error, connection: listed && connectionOf(values) });
  };

  const handleKeyDown = (evt) => {
    if (evt.key !== 'Enter' || isConnected || !CONNECTION.includes(evt.target.name)) return;
    evt.preventDefault();
    if (sources && !check.loading) connect();
  };

  const submit = async (evt) => {
    evt.preventDefault();
    await formik.submitForm();
    setAttempts((number) => number + 1);
  };

  const { added, edited, removed } = changesOf(rows);
  const zoneName = hostZones.find(({ id }) => id === zoneId)?.name;
  const activeAccounts = (zone) =>
    accounts[zone] === undefined ? 'all active accounts' : count(accounts[zone], 'active account');

  const setSaving = (isRunning) => {
    saving.current = isRunning;
    setIsSaving(isRunning);
  };

  const ask = (next) => {
    setQuestion(next);
    confirmRef.current.open();
  };

  const send = ({ body, names }) => {
    if (saving.current) return;
    // after a success it stays so: the dialogs are still fading out
    setSaving(true);
    (host.id
      ? HttpService().put(`${api.hosts}/${host.id}`, body)
      : HttpService().post(api.hosts, body)
    )
      .then((res) => {
        Http.success(res);
        // it takes long with a slow server, and the admin may have closed the form
        if (isOpen.current) refrence.current.close();
        (host.id ? editRow : createRow)(res.data);
      })
      .catch((err) => {
        setSaving(false);
        const { code, message } = err?.response?.data?.detail ?? {};
        if (code === 'accounts_not_removed' && isOpen.current) {
          ask({
            texts: [
              message,
              `You can remove ${names} from Elora only. The accounts then stay on the server and may still work there.`
            ],
            ...ELORA_ONLY,
            names,
            body: { ...body, elora_only: true }
          });
          return;
        }
        confirmRef.current?.close();
        Http.error(err);
      });
  };

  const handleSubmit = (form) => {
    if (added.length && !isConnected) {
      Notification.danger('Connect again before you save new inbounds');
      return;
    }
    const picked = [...added, ...edited];
    if (picked.some(({ remark }) => !remark.trim())) {
      setShowErrors(true);
      Notification.danger('Enter a name for each new or changed inbound');
      return;
    }
    const body = {
      ...requestOf(form),
      ...((!host.id || picked.length > 0) && {
        inbounds: picked.map((row) => pick(row, ['key', 'remark', 'flow', 'copy_of']))
      }),
      ...(removed.length > 0 && { removed_inbounds: removed.map(({ id }) => id) })
    };

    const names = removed.map(({ label }) => label).join(', ');
    const turnsOff = host.id && host.enable && !form.enable;
    const texts = [];
    if (removed.length) {
      const links = removed.reduce((sum, row) => sum + row.links, 0);
      const lost = links
        ? `${count(links, 'link')} will be deleted, and customers no longer get them. `
        : '';
      texts.push(
        `Remove ${names} from this host?`,
        `${lost}Elora's accounts on these inbounds are deleted on the server. This can't be undone.`
      );
    }
    if (turnsOff) {
      const affected = `${count(host.inbounds_on, 'inbound')} and ${activeAccounts(host.host_zone_id)}`;
      texts.push(
        `Turn off ${host.name}? This affects ${affected}: customers no longer get its links, and its accounts are turned off on the server.`
      );
    }
    if (!texts.length) {
      send({ body });
      return;
    }
    const label = removed.length ? 'Remove' : 'Turn off';
    ask({ texts, label: removed.length && turnsOff ? 'Remove and turn off' : label, names, body });
  };

  const hint = () => {
    if (isConnected) return rows.length ? '' : 'x-ui has no inbounds. Add one there, then connect.';
    if (check.connection) return 'The connection changed. Connect again to tick new inbounds.';
    return host.id
      ? 'Connect to see the other inbounds in x-ui.'
      : 'Connect to see the inbounds in x-ui.';
  };

  const notes = [
    added.length > 0 &&
      zoneName &&
      (values.enable
        ? [
            'info',
            `${upperFirst(activeAccounts(zoneId))} in zone ${zoneName} will be created on ${count(added.length, 'inbound')} within about a minute.`
          ]
        : ['info', 'The host is off. Accounts are created after you turn it on.']),
    added.some(({ copy_of }) => copy_of) && [
      'info',
      'Links that may still lead to the old server, or have their own values, start hidden. Check them on the Inbounds page.'
    ],
    host.id &&
      (host.enable || host.accounts_off === 'pending') &&
      host.domain &&
      values.domain.trim() !== host.domain && [
        'warning',
        host.enable
          ? 'Accounts on the old server stay on. Turn the host off first if they should stop.'
          : 'Accounts on the old server may stay on. Wait until the host says Off, then change the address.'
      ],
    host.id &&
      zoneId !== host.host_zone_id && [
        'warning',
        `The zone changes: accounts of zone ${host.host_zone?.name} will be removed from the server, and those of zone ${zoneName} will be created.`
      ],
    edited.some(({ flow, saved }) => flow !== saved.flow) && ['warning', FLOW_CHANGES]
  ].filter(Boolean);

  const isToken = values.sign_in === 'token';

  return (
    <FormikProvider value={formik}>
      <Form ref={formRef} onSubmit={submit} onKeyDown={handleKeyDown}>
        <Title>1. Connection</Title>
        <Grid container spacing={2}>
          <Grid item xs={12} md={6}>
            <TextField name="name" label="Name" />
          </Grid>
          <Grid item xs={12} md={6}>
            <Select name="host_zone_id" label="Zone" options={hostZones} isLoading={isLoading} />
          </Grid>
          <Grid item xs={12} md={6}>
            <TextField name="domain" label="Panel address" helperText="A domain or an IP address" />
          </Grid>
          <Grid item xs={12} sm={6} md={3}>
            <TextField name="port" label="Port" />
          </Grid>
          <Grid item xs={12} sm={6} md={3} alignSelf="center">
            <Switch name="master" label="Use HTTPS" />
          </Grid>
          <Grid item xs={12} md={6}>
            <TextField name="api_path" label="Panel path" />
          </Grid>
          <Grid item xs={12}>
            <Radio
              name="sign_in"
              label="Sign in with"
              options={signIns}
              row
              onChange={() => formik.setFieldValue('password', '')}
            />
          </Grid>
          {!isToken && (
            <Grid item xs={12} md={6}>
              <TextField name="username" label="Username" />
            </Grid>
          )}
          <Grid item xs={12} md={6}>
            <TextField
              name="password"
              label={isToken ? 'API token' : 'Password'}
              type="password"
              helperText={passwordHelp(host, values.sign_in)}
            />
          </Grid>
        </Grid>
        <Button
          variant="outlined"
          onClick={connect}
          isLoading={check.loading}
          disabled={!sources}
          sx={{ my: 2 }}
        >
          Connect
        </Button>
        <Steps {...pick(check, ['hostName', 'loading', 'steps', 'error'])} />

        <Title>2. Inbounds</Title>
        {sources === null && <Loading size={35} />}
        {sources === false && (
          <Box role="alert">
            <Typography color="error">
              The saved inbounds could not be loaded. You can still change the other settings.
            </Typography>
            <Button variant="outlined" onClick={loadSources}>
              Try again
            </Button>
          </Box>
        )}
        {sources && (
          <>
            <Typography role="status" color="text.secondary">
              {hint()}
            </Typography>
            {rows.length > 0 && (
              <Picker
                rows={rows}
                setRows={setRows}
                onChange={changeRow}
                ready={isConnected}
                showErrors={showErrors}
              />
            )}
          </>
        )}
        <Box role="status">
          {notes.map(([severity, text]) => (
            // the box around them is announced
            <Alert key={text} role="none" severity={severity} sx={{ mt: 1 }}>
              {text}
            </Alert>
          ))}
        </Box>

        <Title>3. Options</Title>
        <Grid container spacing={2}>
          <Grid item xs={12} md={6}>
            <TextField
              name="link_address"
              label="Address for customer links"
              helperText="Leave empty to use the panel address"
            />
          </Grid>
          <Grid item xs={12} md={6}>
            <TextField name="ip" label="IP" helperText="Optional" />
          </Grid>
          <Grid item xs={12}>
            <Switch name="enable" label="Host is on" />
          </Grid>
        </Grid>

        <DialogActions>
          <Button variant="text" color="inherit" onClick={() => refrence.current.close()}>
            Cancel
          </Button>
          <Button type="submit" isLoading={isSaving} color="primary">
            Save
          </Button>
        </DialogActions>
      </Form>
      <Danger
        refrence={confirmRef}
        onDelete={() => send(question)}
        onDeleteLoading={isSaving}
        onDeleteLabel={question.label}
        consent={question.consent}
        title={question.texts?.map((text) => (
          <Box key={text} component="span" display="block" mb={1} sx={{ overflowWrap: 'anywhere' }}>
            {text}
          </Box>
        ))}
      />
    </FormikProvider>
  );
};

export default memo(AddEdit);
