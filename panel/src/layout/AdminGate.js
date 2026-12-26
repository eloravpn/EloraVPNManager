import { useCallback, useEffect, useState } from 'react';
import { useDispatch } from 'react-redux';
import { Alert, Box, CircularProgress } from '@mui/material';
import Button from 'components/button';
import { ADMIN_CHANGED } from 'components/httpService';
import useMe from 'hooks/useMe';
import { loadMe, setMe } from 'store/action/me';
import ChangePassword from './ChangePassword';

/** Shows the panel only once the server said who is signed in and what they may do. */
const AdminGate = ({ children }) => {
  const dispatch = useDispatch();
  const me = useMe();
  const [failed, setFailed] = useState(false);

  const load = useCallback(() => {
    setFailed(false);
    return dispatch(loadMe()).catch(() => setFailed(true));
  }, [dispatch]);

  useEffect(() => {
    load();
    window.addEventListener(ADMIN_CHANGED, load);
    return () => {
      window.removeEventListener(ADMIN_CHANGED, load);
      dispatch(setMe(null));
    };
  }, [load, dispatch]);

  if (!me) {
    return (
      <Box component="main" display="flex" justifyContent="center" p={4}>
        {failed ? (
          <Alert severity="error" action={<Button onClick={load}>Try again</Button>}>
            Your profile could not be loaded.
          </Alert>
        ) : (
          <CircularProgress aria-label="Loading" />
        )}
      </Box>
    );
  }
  return me.must_change_password ? <ChangePassword /> : children;
};

export default AdminGate;
