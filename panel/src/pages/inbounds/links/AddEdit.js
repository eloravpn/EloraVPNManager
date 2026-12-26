import { useEffect } from 'react';
import { DialogActions, Grid } from '@mui/material';
import { Form, Formik } from 'formik';
import { mapValues, pick } from 'lodash';
import * as yup from 'yup';
import Button from 'components/button';
import MultipleSelect from 'components/formik/multiSelect';
import Select from 'components/formik/select';
import Switch from 'components/formik/switch';
import TextField from 'components/formik/textfield';
import useInbounds from 'hooks/useInbound';
import { formValues } from 'utils';
import { types } from '../add_edit/AddEdit';
import useSaveLink from './useSaveLink';

const PORT = 'Port must be a whole number';
const text = (label, max) => yup.string().max(max).label(label);
const choice = (label) => yup.string().nullable().required().label(label);

const validationSchema = yup.object({
  remark: text('Name', 128).required(),
  address: text('Address', 128),
  host: text('Request Host', 128),
  sni: text('SNI', 128),
  domain: text('Search label', 128),
  path: text('Path', 400),
  pbk: text('PBK', 400),
  sid: text('SID', 400),
  spx: text('SPX', 400),
  inbound_id: yup.number().required(),
  port: yup.number().typeError(PORT).integer(PORT).required('Port is required'),
  security: choice('Security'),
  finger_print: choice('Finger print'),
  type: choice('Type'),
  network: choice('Network')
});

export const securities = [
  { id: 'tls', name: 'TLS' },
  { id: 'reality', name: 'REALITY' },
  { id: 'none', name: 'None' }
];
export const alpns = [
  { id: 'h2', name: 'h2' },
  { id: 'h3', name: 'h3' },
  { id: 'http/1.1', name: 'http/1.1' }
];
const networks = [
  { id: 'ws', name: 'Websocket' },
  { id: 'tcp', name: 'TCP' },
  { id: 'grpc', name: 'gRPC' },
  { id: 'kcp', name: 'kcp' },
  { id: 'http', name: 'http' },
  { id: 'httpupgrade', name: 'httpupgrade' },
  { id: 'splithttp', name: 'splithttp' }
];
const fingerPrints = [
  { id: 'none', name: 'None' },
  { id: 'chrome', name: 'Chrome' },
  { id: 'firefox', name: 'FireFox' }
];

const texts = {
  remark: '',
  domain: '',
  host: '',
  sni: '',
  address: '',
  path: '',
  pbk: '',
  sid: '',
  spx: ''
};
const initialForm = {
  ...texts,
  port: '',
  alpns: [],
  security: 'tls',
  type: 'vless',
  enable: true,
  develop: false,
  finger_print: 'none',
  network: 'ws'
};

// old rows may hold null
const editForm = (link) => ({
  ...formValues(initialForm, link),
  ...mapValues(pick(link, Object.keys(texts)), (value) => value ?? ''),
  id: link.id,
  inbound_id: link.inbound_id,
  port: link.port ?? '',
  enable: Boolean(link.enable),
  develop: Boolean(link.develop)
});

/** A pinned link: it has all its values itself. New links use FollowForm. */
const AddEdit = ({ initial, onCancel, onSaved }) => {
  const { save, isSaving } = useSaveLink(initial.id, onSaved);
  const { getInbounds, inbounds, isLoading } = useInbounds();

  useEffect(() => {
    getInbounds();
  }, [getInbounds]);

  return (
    <Formik
      initialValues={editForm(initial)}
      validationSchema={validationSchema}
      // the server refuses it when the link was switched meanwhile
      onSubmit={(values) => save({ ...values, pinned: true })}
    >
      <Form>
        <Grid container spacing={12} rowSpacing={2}>
          <Grid item xs={12} md={4}>
            <TextField name="remark" label="Name" />
          </Grid>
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
          <Grid item xs={12} md={4}>
            <TextField name="address" label="Address" />
          </Grid>
          <Grid item xs={12} md={4}>
            <TextField name="port" label="Port" />
          </Grid>
          <Grid item xs={12} md={4}>
            <TextField name="host" label="Request Host" />
          </Grid>
          <Grid item xs={12} md={4}>
            <TextField name="sni" label="SNI" />
          </Grid>
          <Grid item xs={12} md={4}>
            <TextField name="path" label="Path" />
          </Grid>
          <Grid item xs={12} md={4}>
            <TextField
              name="domain"
              label="Search label"
              helperText="Never in the link itself. The search here and ?q= in subscription addresses use it."
            />
          </Grid>
          <Grid item xs={12} md={4}>
            <TextField name="pbk" label="PBK" />
          </Grid>
          <Grid item xs={12} md={4}>
            <TextField name="sid" label="SID" />
          </Grid>
          <Grid item xs={12} md={4}>
            <TextField name="spx" label="SPX" />
          </Grid>
          <Grid item xs={12} md={4}>
            <MultipleSelect name="alpns" label="ALPN" labelName="name" options={alpns} />
          </Grid>
          <Grid item xs={12} md={4}>
            <Select name="security" label="Security" options={securities} />
          </Grid>
          <Grid item xs={12} md={4}>
            <Select name="finger_print" label="Finger Print" options={fingerPrints} />
          </Grid>
          <Grid item xs={12} md={4}>
            <Select name="type" label="Type" options={types} />
          </Grid>
          <Grid item xs={12} md={4}>
            <Select name="network" label="Network" options={networks} />
          </Grid>
          <Grid item xs={12} md={4}>
            <Switch name="enable" label="Enable" />
            <Switch name="develop" label="Develop (test only)" />
          </Grid>
        </Grid>

        <DialogActions>
          <Button variant="text" color="inherit" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="submit" isLoading={isSaving} color="primary">
            Save
          </Button>
        </DialogActions>
      </Form>
    </Formik>
  );
};

export default AddEdit;
