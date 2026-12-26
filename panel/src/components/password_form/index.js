import { useState } from 'react';
import { Alert, Stack } from '@mui/material';
import { Form, Formik } from 'formik';
import * as yup from 'yup';
import Button from 'components/button';
import TextField from 'components/formik/textfield';
import Http from 'components/httpService/Http';
import { changePassword } from 'services/adminService';
import { passwordError } from 'utils/passwordError';

// as the server counts: an emoji is one character
const characters = (text) => [...(text || '')].length;

// The server checks the rest: common passwords and the username.
const validationSchema = yup.object({
  current_password: yup.string().required('Enter your current password'),
  new_password: yup
    .string()
    .required('Enter a new password')
    .test('length', 'Use at least 12 characters', (value) => characters(value) >= 12),
  repeated: yup
    .string()
    .required('Repeat the new password')
    .oneOf([yup.ref('new_password')], 'The two passwords are not the same')
});

const EMPTY = { current_password: '', new_password: '', repeated: '' };

/** `onDone` runs after the new token is saved. */
const PasswordForm = ({ onDone }) => {
  const [error, setError] = useState('');

  const save = ({ current_password, new_password }, { resetForm }) => {
    setError('');
    return changePassword(current_password, new_password)
      .then(() => {
        resetForm();
        return onDone();
      })
      .catch((err) => {
        const text = passwordError(err);
        if (text) setError(text);
        else Http.error(err);
      });
  };

  return (
    <Formik initialValues={EMPTY} validationSchema={validationSchema} onSubmit={save}>
      {({ isSubmitting }) => (
        <Form noValidate>
          <Stack spacing={2.5}>
            {error && (
              <Alert severity="error" role="alert">
                {error}
              </Alert>
            )}
            <TextField
              id="current_password"
              name="current_password"
              label="Current password"
              type="password"
              autoComplete="current-password"
            />
            <TextField
              id="new_password"
              name="new_password"
              label="New password"
              type="password"
              helperText="At least 12 characters. A few unrelated words work well."
            />
            <TextField
              id="repeated"
              name="repeated"
              label="Repeat the new password"
              type="password"
            />
            <Button type="submit" isLoading={isSubmitting} sx={{ alignSelf: 'flex-start' }}>
              Change password
            </Button>
          </Stack>
        </Form>
      )}
    </Formik>
  );
};

export default PasswordForm;
