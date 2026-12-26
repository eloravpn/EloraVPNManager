import { useState } from 'react';
import {
  Alert,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Stack,
  Typography
} from '@mui/material';
import { Form, Formik } from 'formik';
import * as yup from 'yup';
import Button from 'components/button';
import Select from 'components/formik/select';
import TextField from 'components/formik/textfield';
import Http from 'components/httpService/Http';
import { createAdmin, updateAdmin } from 'services/adminService';
import { passwordError } from 'utils/passwordError';

const ROLES = [
  { id: 'admin', name: 'Admin' },
  { id: 'owner', name: 'Owner' }
];

const validationSchema = yup.object({
  username: yup
    .string()
    .required('Enter a username')
    .matches(
      /^[A-Za-z0-9._-]{3,64}$/,
      'Use 3 to 64 English letters, digits, dots, dashes or underscores'
    ),
  full_name: yup.string().max(128, 'At most 128 characters'),
  email_address: yup.string().email('This is not an email address').max(254),
  phone_number: yup.string().max(32, 'At most 32 characters')
});
// a username from before this rule stays as it is
const editSchema = validationSchema.omit(['username']);

const AdminForm = ({ admin, isSelf, onClose, onCreated, onSaved }) => {
  const [error, setError] = useState('');
  const isNew = !admin;
  const needsPassword = ({ role }) => isNew || role !== admin.role;

  const validate = (values) =>
    needsPassword(values) && !values.password ? { password: 'Enter your password' } : {};

  const save = ({ username, role, password, ...contact }) => {
    setError('');
    const request = isNew
      ? createAdmin({ username, role, ...contact }, password).then(onCreated)
      : updateAdmin(
          admin.id,
          { ...contact, ...(role !== admin.role && { role }) },
          role !== admin.role && password
        ).then(onSaved);
    return request.catch((err) => {
      const text = passwordError(err);
      if (text) setError(text);
      else Http.error(err);
    });
  };

  return (
    <Formik
      initialValues={{
        username: admin?.username ?? '',
        role: admin?.role ?? 'admin',
        full_name: admin?.full_name ?? '',
        email_address: admin?.email_address ?? '',
        phone_number: admin?.phone_number ?? '',
        password: ''
      }}
      validationSchema={isNew ? validationSchema : editSchema}
      validate={validate}
      onSubmit={save}
    >
      {({ values, isSubmitting }) => (
        <Form noValidate>
          <DialogTitle>{isNew ? 'Add admin' : `Edit ${admin.username}`}</DialogTitle>
          <DialogContent>
            <Stack spacing={2.5} sx={{ pt: 1 }}>
              {error && (
                <Alert severity="error" role="alert">
                  {error}
                </Alert>
              )}
              {isNew && <TextField id="username" name="username" label="Username" />}
              <TextField id="full_name" name="full_name" label="Name" />
              <TextField id="email_address" name="email_address" label="Email" />
              <TextField id="phone_number" name="phone_number" label="Phone" />
              {!isSelf && (
                <div>
                  <Select name="role" label="Role" options={ROLES} />
                  <Typography variant="caption" color="text.secondary">
                    Only owners can open Admins, Settings, Zones, Hosts and Inbounds.
                  </Typography>
                </div>
              )}
              {needsPassword(values) && (
                <TextField
                  id="password"
                  name="password"
                  label="Your password"
                  type="password"
                  autoComplete="current-password"
                />
              )}
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button variant="text" color="inherit" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" isLoading={isSubmitting}>
              {isNew ? 'Add admin' : 'Save'}
            </Button>
          </DialogActions>
        </Form>
      )}
    </Formik>
  );
};

/** Without `admin` it adds one. `onCreated` gets { admin, temporary_password }. */
const AddEditAdmin = ({ open, onClose, ...props }) => (
  <Dialog
    open={open}
    onClose={(event, reason) => reason === 'escapeKeyDown' && onClose()}
    maxWidth="xs"
    fullWidth
  >
    <AdminForm onClose={onClose} {...props} />
  </Dialog>
);

export default AddEditAdmin;
