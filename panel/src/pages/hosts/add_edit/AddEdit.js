import { memo, useEffect, useRef, useState } from 'react';
import { DialogActions, Grid } from '@mui/material';
import { Form, Formik } from 'formik';
import TextField from 'components/formik/textfield';
import Select from 'components/formik/select';
import * as yup from 'yup';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';
import Switch from 'components/formik/switch';
import Button from 'components/button';
import useHostZones from '../../../hooks/useHostZones';
import HostCheckDialog from '../check';

const PORT_RANGE = 'Port must be a whole number between 1 and 65535';

const validationSchema = yup.object({
  name: yup.string().required(),
  port: yup
    .number()
    .typeError(PORT_RANGE)
    .integer(PORT_RANGE)
    .min(1, PORT_RANGE)
    .max(65535, PORT_RANGE)
    .required('Port is required'),
  host_zone_id: yup.number().required(),
  type: yup.string().required(),
  enable: yup.boolean().required(),
  master: yup.boolean().required(),
  // blank: the server stores the domain
  ip: yup
    .string()
    .matches(
      /^(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$/,
      { message: 'Is not in correct IP Address', excludeEmptyString: true }
    ),
  domain: yup
    .string()
    .matches(
      /(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9][a-z0-9-]{0,61}[a-z0-9]/,
      'Is not in correct Domain'
    )
    .required()
});

// what a connection check needs; the other fields may still be empty
const CHECK_FIELDS = ['domain', 'ip', 'port', 'type', 'password'];

const types = [{ id: 'X-UI-MHSANAEI', name: 'X-UI-MHSANAEI' }];

const initialForm = {
  name: '',
  domain: '',
  port: '',
  username: '',
  password: '',
  ip: '',
  api_path: '/panel/api',
  enable: true,
  master: false,
  type: '',
  host_zone_id: ''
};

// the form's own fields from a saved host; a blank password keeps the saved one
const editForm = (host) => ({
  ...Object.fromEntries([...Object.keys(initialForm), 'id'].map((key) => [key, host[key]])),
  // the server leaves out an ip that is the domain
  ip: host.ip ?? '',
  password: ''
});

const passwordHelp = (host) => {
  if (!host?.id) return null;
  return host.has_password ? 'Leave empty to keep the saved password' : 'No password saved';
};

const AddEdit = (props) => {
  const { refrence, initial, createRow, editRow } = props;
  const [postDataLoading, setPostDataLoading] = useState(false);
  const { getHostZones, hostZones, isLoading } = useHostZones();
  const checkRef = useRef();

  useEffect(() => {
    getHostZones();
    return () => {};
  }, [getHostZones]);

  const handleCreate = (values) => {
    setPostDataLoading(true);
    HttpService()
      .post(api.hosts, values)
      .then((res) => {
        Http.success(res);
        refrence.current.changeStatus();
        createRow(res.data);
      })
      .catch((err) => Http.error(err))
      .finally(() => {
        setPostDataLoading(false);
      });
  };

  const handleEdit = (values) => {
    setPostDataLoading(true);
    HttpService()
      .put(`${api.hosts}/${initial?.id}`, values)
      .then((res) => {
        Http.success(res);
        refrence.current.changeStatus();
        editRow(res.data);
      })
      .catch((err) => Http.error(err))
      .finally(() => {
        setPostDataLoading(false);
      });
  };

  const testConnection = async ({ values, touched, validateForm, setTouched }) => {
    const errors = await validateForm();
    const invalid = CHECK_FIELDS.filter((name) => errors[name]);
    if (invalid.length) {
      setTouched({ ...touched, ...Object.fromEntries(invalid.map((name) => [name, true])) });
      return;
    }
    checkRef.current.run(
      `${api.middleware}/hosts/test-connection`,
      values,
      values.name || values.domain
    );
  };

  return (
    <Formik
      initialValues={initial?.id ? editForm(initial) : initialForm}
      validationSchema={
        initial?.id
          ? validationSchema
          : validationSchema.shape({ password: yup.string().required() })
      }
      onSubmit={(values) => {
        initial?.id ? handleEdit(values) : handleCreate(values);
      }}
    >
      {(form) => (
        <Form>
          <Grid container spacing={12} rowSpacing={2}>
            <Grid item xs={12} md={4}>
              <TextField name="name" label="Name" />
            </Grid>
            <Grid item xs={12} md={4}>
              <TextField name="domain" label="Domain" />
            </Grid>
            <Grid item xs={12} md={4}>
              <TextField name="port" label="Port" />
            </Grid>

            <Grid item xs={12} md={4}>
              <Select name="type" label="Type" options={types} />
            </Grid>

            <Grid item xs={12} md={4}>
              <TextField name="username" label="Username" />
            </Grid>
            <Grid item xs={12} md={4}>
              <TextField
                name="password"
                label="Password"
                type="password"
                helperText={passwordHelp(initial)}
              />
            </Grid>
            <Grid item xs={12} md={4}>
              <TextField name="ip" label="IP" />
            </Grid>
            <Grid item xs={12} md={4}>
              <TextField name="api_path" label="API path" />
            </Grid>
            <Grid item xs={12} md={4}>
              <Select
                name="host_zone_id"
                label="Zone"
                labelName={'name'}
                options={hostZones}
                isLoading={isLoading}
                displayEmpty={true}
              />
            </Grid>
            <Grid item xs={12} md={4}>
              <Switch name="enable" label="Enable" />
              <Switch name="master" label="Master" />
            </Grid>
          </Grid>
          <DialogActions>
            <Button variant="outlined" onClick={() => testConnection(form)} sx={{ mr: 'auto' }}>
              Test connection
            </Button>
            <Button variant="text" color="inherit" onClick={() => refrence.current.changeStatus()}>
              Cancel
            </Button>
            <Button type="submit" isLoading={postDataLoading} color="primary">
              Save
            </Button>
          </DialogActions>
          <HostCheckDialog ref={checkRef} />
        </Form>
      )}
    </Formik>
  );
};

export default memo(AddEdit);
