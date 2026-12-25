import { useDispatch } from 'react-redux';
import { Box, Paper, Typography } from '@mui/material';
import { useNavigate } from 'react-router-dom';
import Button from 'components/button';
import PasswordForm from 'components/password_form';
import { loadMe } from 'store/action/me';

/** All an admin with a temporary password can see. */
const ChangePassword = () => {
  const dispatch = useDispatch();
  const navigate = useNavigate();

  const logout = () => {
    localStorage.clear();
    navigate('/login');
  };

  return (
    <Box component="main" display="flex" justifyContent="center" p={2}>
      <Paper sx={{ p: 3, width: '100%', maxWidth: 440 }}>
        <Typography variant="h5" component="h1" gutterBottom>
          Choose your own password
        </Typography>
        <Typography color="text.secondary" mb={3}>
          The password you signed in with is temporary. Change it to open the panel.
        </Typography>
        <PasswordForm onDone={() => dispatch(loadMe())} />
        <Button variant="text" onClick={logout} sx={{ mt: 2 }}>
          Logout
        </Button>
      </Paper>
    </Box>
  );
};

export default ChangePassword;
