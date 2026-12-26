import { useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Divider, Stack, Typography } from '@mui/material';
import Button from 'components/button';
import Http from 'components/httpService/Http';
import PasswordForm from 'components/password_form';
import Notification from 'components/toast';
import { Danger } from 'pages/components/alert';
import { signOutEverywhere } from 'services/adminService';

const Security = () => {
  const navigate = useNavigate();
  const confirmRef = useRef();
  const [leaving, setLeaving] = useState(false);

  const signOut = () => {
    setLeaving(true);
    signOutEverywhere()
      .then(() => {
        localStorage.clear();
        navigate('/login');
      })
      .catch((err) => {
        setLeaving(false);
        Http.error(err);
      });
  };

  return (
    <Stack spacing={3}>
      <PasswordForm
        onDone={() => Notification.success('Password changed. Other devices are signed out')}
      />
      <Divider />
      <Typography color="text.secondary">
        Lost a phone, or used a computer that is not yours? This ends every login of yours, this one
        too.
      </Typography>
      <Button
        variant="outlined"
        color="error"
        sx={{ alignSelf: 'flex-start' }}
        onClick={() => confirmRef.current.open()}
      >
        Sign out everywhere
      </Button>
      <Danger
        refrence={confirmRef}
        title="Every device that uses your account has to sign in again, this one too."
        onDelete={signOut}
        onDeleteLabel="Sign out everywhere"
        onDeleteLoading={leaving}
      />
    </Stack>
  );
};

export default Security;
