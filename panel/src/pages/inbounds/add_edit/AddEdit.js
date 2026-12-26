import { memo, useEffect, useRef, useState } from 'react';
import { Alert, Box, DialogActions, Grid } from '@mui/material';
import { Form, Formik } from 'formik';
import TextField from 'components/formik/textfield';
import Select from 'components/formik/select';
import * as yup from 'yup';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';
import Switch from 'components/formik/switch';
import { Danger } from 'pages/components/alert';
import Button from 'components/button';
import { formValues } from 'utils';

const KEY = 'x-ui id must be a whole number';

const validationSchema = yup.object({
  remark: yup.string().trim().max(128).required().label('Name'),
  host_id: yup.number().required().label('Host'),
  key: yup.number().typeError(KEY).integer(KEY).required('x-ui id is required'),
  type: yup.string().required()
});

export const types = [
  { id: 'vless', name: 'VLESS' },
  { id: 'vmess', name: 'VMESS' },
  { id: 'trojan', name: 'Trojan' },
  { id: 'shadowsocks', name: 'Shadowsocks' }
];

export const flows = [
  { id: null, name: 'None' },
  { id: 'xtls-rprx-vision', name: 'xtls-rprx-vision' },
  { id: 'xtls-rprx-vision-udp443', name: 'xtls-rprx-vision-udp443' }
];

export const FLOW_CHANGES =
  'The flow changes: connections on these inbounds may drop for a few minutes.';

const initialForm = {
  remark: '',
  host_id: '',
  key: '',
  type: 'vless',
  flow: null,
  enable: true
};

// the form's own fields from a saved inbound; old rows may hold null
const editForm = (inbound) => ({
  ...formValues(initialForm, inbound),
  id: inbound.id,
  remark: inbound.remark ?? '',
  enable: Boolean(inbound.enable)
});

const AddEdit = (props) => {
  const { refrence, initial, editRow } = props;
  const [postDataLoading, setPostDataLoading] = useState(false);

  const [inbound] = useState(initial);
  const confirmRef = useRef();
  const [asked, setAsked] = useState();
  const isOpen = useRef();
  useEffect(() => {
    isOpen.current = true;
    return () => {
      isOpen.current = false;
    };
  }, []);

  const send = (values) => {
    setPostDataLoading(true);
    HttpService()
      .put(`${api.inbounds}/${inbound.id}`, values)
      .then((res) => {
        Http.success(res);
        confirmRef.current?.close();
        // another form may be open by now
        if (isOpen.current) refrence.current.close();
        editRow(res.data);
      })
      .catch((err) => {
        confirmRef.current?.close();
        Http.error(err);
      })
      .finally(() => {
        setPostDataLoading(false);
      });
  };

  const handleEdit = (values) => {
    if (inbound.enable && inbound.host.enable && !values.enable) {
      setAsked(values);
      confirmRef.current.open();
      return;
    }
    send(values);
  };

  // x-ui has it under this id: the server refuses another one
  const keyFixed = ['ok', 'off'].includes(inbound.x_ui_state);

  // only VLESS has a flow; without a port x-ui was never read and the protocol is a guess
  const canFlow = inbound.protocol === 'vless' || inbound.port == null || Boolean(inbound.flow);

  return (
    <Formik
      initialValues={editForm(inbound)}
      validationSchema={validationSchema}
      onSubmit={handleEdit}
    >
      {({ values }) => (
        <Form>
          <Grid container spacing={12} rowSpacing={2}>
            <Grid item xs={12} md={4}>
              <TextField name="remark" label="Name" />
            </Grid>
            {!keyFixed && (
              <Grid item xs={12} md={4}>
                <TextField name="key" label="x-ui id" helperText="The inbound's ID in x-ui" />
              </Grid>
            )}
            {canFlow && (
              <Grid item xs={12} md={4}>
                <Select name="flow" label="Flow" options={flows} />
              </Grid>
            )}
            <Grid item xs={12} md={4}>
              <Switch name="enable" label="Accounts on" />
            </Grid>
          </Grid>
          <Box role="status">
            {(values.flow || null) !== (inbound.flow || null) && (
              // the box around it is announced
              <Alert role="none" severity="warning" sx={{ mt: 2 }}>
                {FLOW_CHANGES}
              </Alert>
            )}
          </Box>

          <DialogActions>
            <Button variant="text" color="inherit" onClick={() => refrence.current.close()}>
              Cancel
            </Button>
            <Button type="submit" isLoading={postDataLoading} color="primary">
              Save
            </Button>
          </DialogActions>
          <Danger
            refrence={confirmRef}
            onDelete={() => send(asked)}
            onDeleteLoading={postDataLoading}
            onDeleteLabel="Turn off"
            title={`Turn off the accounts of "${inbound.remark ?? 'No Name'}"? Customers no longer get its links, and its accounts are turned off on the server.`}
          />
        </Form>
      )}
    </Formik>
  );
};

export default memo(AddEdit);
