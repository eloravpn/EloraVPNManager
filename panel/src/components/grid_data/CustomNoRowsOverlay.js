import { Stack, Typography } from '@mui/material';

const CustomNoRowsOverlay = ({ failed }) => (
  <Stack height="100%" minHeight={96} alignItems="center" justifyContent="center">
    <Typography color="text.secondary">{failed ? 'Not loaded' : 'Nothing to show'}</Typography>
  </Stack>
);

export default CustomNoRowsOverlay;
