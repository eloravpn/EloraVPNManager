import { memo, useEffect, useState } from 'react';
import { DialogActions, Grid } from '@mui/material';
import { Form, Formik } from 'formik';
import TextField from 'components/formik/textfield';
import Select from 'components/formik/select';
import * as yup from 'yup';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';
import Switch from 'components/formik/switch';
import useHosts from 'hooks/useHosts';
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

const flows = [
  { id: null, name: 'None' },
  { id: 'xtls-rprx-vision', name: 'xtls-rprx-vision' },
  { id: 'xtls-rprx-vision-udp443', name: 'xtls-rprx-vision-udp443' }
];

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
  const { refrence, initial, createRow, editRow } = props;
  const [postDataLoading, setPostDataLoading] = useState(false);

  const { getHosts, hosts, isLoading } = useHosts();

  useEffect(() => {
    getHosts();
    return () => {};
  }, [getHosts]);

  const handleCreate = (values) => {
    setPostDataLoading(true);
    HttpService()
      .post(api.inbounds, values)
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
      .put(`${api.inbounds}/${initial?.id}`, values)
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

  return (
    <Formik
      initialValues={initial?.id ? editForm(initial) : initialForm}
      validationSchema={validationSchema}
      onSubmit={(values) => {
        initial.id ? handleEdit(values) : handleCreate(values);
      }}
    >
      {() => (
        <Form>
          <Grid container spacing={12} rowSpacing={2}>
            <Grid item xs={12} md={4}>
              <TextField name="remark" label="Name" />
            </Grid>
            <Grid item xs={12} md={4}>
              <Select name="host_id" label="Host" options={hosts} isLoading={isLoading} />
            </Grid>
            <Grid item xs={12} md={4}>
              <TextField name="key" label="x-ui id" helperText="The inbound's ID in x-ui" />
            </Grid>
            {/* after the first read x-ui says the type */}
            {(!initial?.id || initial.x_ui_state === 'not_read') && (
              <Grid item xs={12} md={4}>
                <Select name="type" label="Type" options={types} />
              </Grid>
            )}
            <Grid item xs={12} md={4}>
              <Select name="flow" label="Flow" options={flows} />
            </Grid>
            <Grid item xs={12} md={4}>
              <Switch name="enable" label="Accounts on" />
            </Grid>
          </Grid>

          <DialogActions>
            <Button variant="text" color="inherit" onClick={() => refrence.current.changeStatus()}>
              Cancel
            </Button>
            <Button type="submit" isLoading={postDataLoading} color="primary">
              Save
            </Button>
          </DialogActions>
        </Form>
      )}
    </Formik>
  );
};

export default memo(AddEdit);
