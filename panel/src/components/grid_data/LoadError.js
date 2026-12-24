import { Alert, Button } from '@mui/material';

/** A list that failed to load must not read as an empty one. */
const LoadError = ({ hasRows, onRetry }) => (
  <Alert
    severity="error"
    sx={{ mb: 1 }}
    action={
      <Button color="inherit" size="small" onClick={onRetry}>
        Retry
      </Button>
    }
  >
    {hasRows
      ? 'This list could not be refreshed. The rows below may be out of date.'
      : 'This list could not be loaded.'}
  </Alert>
);

export default LoadError;
