import { useEffect } from 'react';
import { DialogActions, FormHelperText, Grid, Typography } from '@mui/material';
import { Form, Formik } from 'formik';
import { mapValues, pick } from 'lodash';
import * as yup from 'yup';
import Button from 'components/button';
import MultipleSelect from 'components/formik/multiSelect';
import Select from 'components/formik/select';
import Switch from 'components/formik/switch';
import TextField from 'components/formik/textfield';
import useInbounds from 'hooks/useInbound';
import { alpns, securities } from './AddEdit';
import useSaveLink from './useSaveLink';

// a list shows nothing for an empty value
const FROM_X_UI = 'x-ui';
const PORT = 'Port must be a whole number from 1 to 65535';
const text = (label, max) => yup.string().max(max).label(label);

const validationSchema = yup.object({
  remark: text('Name', 128),
  address: text('Address', 128),
  host: text('Request Host', 128),
  sni: text('SNI', 128),
  domain: text('Search label', 128),
  path: text('Path', 400),
  pbk: text('Public key', 400),
  sid: text('Short ID', 400),
  spx: text('SpiderX', 400),
  inbound_id: yup.number().required(),
  port: yup
    .number()
    .transform((value, typed) => (typed === '' ? null : value))
    .nullable()
    .typeError(PORT)
    .integer(PORT)
    .min(1, PORT)
    .max(65535, PORT)
});

const named = (names) => names.map((name) => ({ id: name, name }));
const networks = named(['tcp', 'ws', 'grpc', 'kcp', 'httpupgrade', 'xhttp']);
const PATH_NETWORKS = ['ws', 'httpupgrade', 'xhttp'];
// the same as FINGERPRINTS in the server
const fingerPrints = [
  { id: 'none', name: 'None' },
  ...named([
    'chrome',
    'firefox',
    'safari',
    'ios',
    'android',
    'edge',
    '360',
    'qq',
    'random',
    'randomized',
    'randomizednoalpn',
    'unsafe'
  ])
];

const texts = {
  remark: '',
  address: '',
  port: '',
  sni: '',
  host: '',
  path: '',
  domain: '',
  pbk: '',
  sid: '',
  spx: ''
};
const lists = { security: FROM_X_UI, network: FROM_X_UI, finger_print: FROM_X_UI };

const toForm = (link, inboundId) => ({
  ...mapValues(texts, (empty, name) => link?.[name] ?? empty),
  ...mapValues(lists, (empty, name) => link?.[name] ?? empty),
  alpns: link?.alpns ?? [],
  inbound_id: link?.inbound_id ?? inboundId,
  enable: link ? Boolean(link.enable) : true,
  develop: Boolean(link?.develop)
});

const toRequest = (values) => ({
  ...values,
  ...mapValues(pick(values, Object.keys(lists)), (value) => (value === FROM_X_UI ? null : value)),
  pinned: false
});

const Fields = ({ initial, inbound, inbounds, isLoading, values }) => {
  // the link may move to another inbound
  const target = inbounds.find(({ id }) => id === values.inbound_id) ?? inbound;
  const defaults = target?.link_defaults;
  const note = (value) => {
    if (!defaults) return 'From x-ui (not read yet)';
    return value ? `From x-ui: ${value}` : 'From x-ui: empty';
  };
  const used = (name) => (values[name] === FROM_X_UI ? defaults?.[name] : values[name]);
  const security = used('security');
  const network = used('network');
  const usesPath =
    !defaults ||
    (network === defaults.network ? defaults.uses_path : PATH_NETWORKS.includes(network));
  // with its own security or network a link gets none of these from x-ui
  const notUsed = [
    ...(security === defaults?.security ? [] : ['sni', 'finger_print', 'alpns']),
    ...(network === defaults?.network ? [] : ['host', 'path'])
  ];
  const fromXUi = (name) => note(notUsed.includes(name) ? null : defaults?.[name]);

  const textField = (name, label, props) => (
    <Grid item xs={12} md={4}>
      <TextField
        name={name}
        label={label}
        placeholder={fromXUi(name)}
        InputLabelProps={{ shrink: true }}
        {...props}
      />
    </Grid>
  );
  const listField = (name, label, options) => (
    <Grid item xs={12} md={4}>
      <Select
        name={name}
        label={label}
        options={[{ id: FROM_X_UI, name: fromXUi(name) }, ...options]}
      />
    </Grid>
  );

  return (
    <>
      <Typography color="text.secondary" mb={3}>
        {defaults?.internal_only
          ? 'This inbound listens only on its own server. Enter the address and port that customers use.'
          : 'An empty field takes its value from x-ui, also when it changes there later.'}
      </Typography>
      <Grid container spacing={12} rowSpacing={2}>
        {textField('remark', 'Name')}
        <Grid item xs={12} md={4}>
          <Select
            name="inbound_id"
            label="Inbound"
            options={inbounds.map(({ id, remark, host }) => ({
              id,
              name: `${host.name}: ${remark || 'No Name'}`
            }))}
            isLoading={isLoading}
          />
        </Grid>
        {textField('address', 'Address')}
        {textField('port', 'Port')}
        {listField('security', 'Security', securities)}
        {security !== 'none' && textField('sni', 'SNI')}
        {security !== 'none' && listField('finger_print', 'Finger Print', fingerPrints)}
        {security !== 'none' && security !== 'reality' && (
          <Grid item xs={12} md={4}>
            <MultipleSelect name="alpns" label="ALPN" labelName="name" options={alpns} />
            {!values.alpns?.length && (
              <FormHelperText>
                {notUsed.includes('alpns') ? fromXUi('alpns') : note(defaults?.alpns?.join(', '))}
              </FormHelperText>
            )}
          </Grid>
        )}
        {usesPath && textField('host', 'Request Host')}
        {usesPath && textField('path', 'Path')}
        {initial?.network && listField('network', 'Network', networks)}
        {initial?.pbk && textField('pbk', 'Public key')}
        {initial?.sid && textField('sid', 'Short ID')}
        {initial?.spx && textField('spx', 'SpiderX')}
        {textField('domain', 'Search label', {
          placeholder: '',
          helperText:
            'Never in the link itself. The search here and ?q= in subscription addresses use it.'
        })}
        <Grid item xs={12} md={4}>
          <Switch name="enable" label="Show to customers" />
          <Switch name="develop" label="Develop (test only)" />
        </Grid>
      </Grid>
    </>
  );
};

/** A link that follows x-ui. Fields the inbound does not use are hidden, but kept. */
const FollowForm = ({ initial, inbound, onCancel, onSaved }) => {
  const { getInbounds, inbounds, isLoading } = useInbounds();
  const { save, isSaving } = useSaveLink(initial?.id, onSaved);

  useEffect(() => {
    getInbounds();
  }, [getInbounds]);

  return (
    <Formik
      initialValues={toForm(initial, inbound?.id)}
      validationSchema={validationSchema}
      onSubmit={(values) => save(toRequest(values))}
    >
      {({ values }) => (
        <Form>
          <Fields {...{ initial, inbound, inbounds, isLoading, values }} />
          <DialogActions>
            <Button variant="text" color="inherit" onClick={onCancel}>
              Cancel
            </Button>
            <Button type="submit" isLoading={isSaving} color="primary">
              Save
            </Button>
          </DialogActions>
        </Form>
      )}
    </Formik>
  );
};

export default FollowForm;
