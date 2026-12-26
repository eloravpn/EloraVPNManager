import { memo, useState } from 'react';
import { Alert, DialogActions, Grid, Stack } from '@mui/material';
import { Form, Formik } from 'formik';
import TextField from 'components/formik/textfield';
import * as yup from 'yup';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';
import Button from 'components/button';
import { formValues } from 'utils';

const validationSchema = yup.object({
  UVICORN_SSL_CERTFILE: yup.string().nullable(),
  UVICORN_SSL_KEYFILE: yup.string().nullable()
});

// Every field of this tab: only these keys are loaded and saved.
const initialForm = {
  UVICORN_SSL_CERTFILE: '',
  UVICORN_SSL_KEYFILE: ''
};

const SSL = (props) => {
  const { initial, onSaved, managedByDocker } = props;
  const [postDataLoading, setPostDataLoading] = useState(false);

  const handleUpdate = (values) => {
    setPostDataLoading(true);
    HttpService()
      .post(`${api.settings}/bulk`, {
        settings: { ...values }
      })
      .then((res) => {
        Http.success(res);
        onSaved(values);
      })
      .catch((err) => Http.error(err))
      .finally(() => {
        setPostDataLoading(false);
      });
  };

  if (managedByDocker) {
    return <Alert severity="info">HTTPS certificates are managed by Docker.</Alert>;
  }

  return (
    <Formik
      enableReinitialize
      initialValues={formValues(initialForm, initial)}
      validationSchema={validationSchema}
      onSubmit={(values) => {
        handleUpdate(values);
      }}
    >
      {() => (
        <Form>
          <Grid container spacing={12} rowSpacing={2}>
            <Grid item xs={12} md={12}>
              <Stack spacing={4}>
                <TextField
                  id={'UVICORN_SSL_CERTFILE'}
                  name={'UVICORN_SSL_CERTFILE'}
                  label="SSL Public Cert file path"
                  type="text"
                  helperText="Enter the actual path to enable ssl"
                />

                <TextField
                  id={'UVICORN_SSL_KEYFILE'}
                  name={'UVICORN_SSL_KEYFILE'}
                  label="SSL Private Key file path"
                  type="text"
                  helperText="Enter the actual path to enable ssl"
                />
              </Stack>
            </Grid>
          </Grid>
          <DialogActions>
            <Button
              autoFocus
              variant={'outlined'}
              type="submit"
              isLoading={postDataLoading}
              color="primary"
            >
              Save
            </Button>
          </DialogActions>
        </Form>
      )}
    </Formik>
  );
};

export default memo(SSL);
