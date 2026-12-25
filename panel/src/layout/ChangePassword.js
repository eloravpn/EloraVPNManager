import { useDispatch } from 'react-redux';
import { Typography } from '@mui/material';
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
    <main className="login">
      <div className="login__panel">
        <div className="login__card">
          <Typography variant="h1" component="h1" className="login__title">
            Choose your own password
          </Typography>
          <Typography className="login__hint">
            The password you signed in with is temporary. Change it to open the panel.
          </Typography>
          <PasswordForm onDone={() => dispatch(loadMe())} />
          <Button variant="text" onClick={logout} sx={{ mt: 2 }}>
            Logout
          </Button>
        </div>
      </div>
    </main>
  );
};

export default ChangePassword;
