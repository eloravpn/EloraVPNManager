import { Alert } from '@mui/material';
import { Outlet } from 'react-router-dom';
import useMe from 'hooks/useMe';

/** The server refuses these pages' data to an admin anyway; this says so without asking it. */
const OwnerRoute = () =>
  useMe()?.role === 'owner' ? (
    <Outlet />
  ) : (
    <Alert severity="info">Only owners can open this page</Alert>
  );

export default OwnerRoute;
