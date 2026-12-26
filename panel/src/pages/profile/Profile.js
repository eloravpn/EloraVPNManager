import * as yup from 'yup';
import { Typography } from '@mui/material';
import TextField from 'components/formik/textfield';
import useMe from 'hooks/useMe';
import SaveForm from './SaveForm';

const FIELDS = ['full_name', 'email_address', 'phone_number'];

const validationSchema = yup.object({
  full_name: yup.string().max(128, 'At most 128 characters'),
  email_address: yup.string().email('This is not an email address').max(254),
  phone_number: yup.string().max(32, 'At most 32 characters')
});

const Profile = () => {
  const { username, role } = useMe();
  return (
    <SaveForm fields={FIELDS} validationSchema={validationSchema}>
      <Typography>
        Username: <b>{username}</b> ({role === 'owner' ? 'Owner' : 'Admin'})
      </Typography>
      <TextField id="full_name" name="full_name" label="Name" autoComplete="name" />
      <TextField id="email_address" name="email_address" label="Email" autoComplete="email" />
      <TextField id="phone_number" name="phone_number" label="Phone" autoComplete="tel" />
    </SaveForm>
  );
};

export default Profile;
