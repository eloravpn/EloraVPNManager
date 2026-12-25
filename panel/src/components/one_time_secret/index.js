import { Alert, IconButton, InputAdornment, Stack, TextField, Tooltip } from '@mui/material';
import ContentCopyIcon from '@mui/icons-material/ContentCopy';
import Notification from 'components/toast';

/** A value the server shows only once. */
const OneTimeSecret = ({ label, value, note }) => {
  const copy = () =>
    navigator.clipboard
      .writeText(value)
      .then(() => Notification.success('Copied'))
      .catch(() => Notification.danger('Could not copy. Select the text and copy it'));

  return (
    <Stack spacing={2}>
      <TextField
        label={label}
        value={value}
        fullWidth
        onFocus={(e) => e.target.select()}
        InputProps={{
          readOnly: true,
          // l, I and 1 look different
          sx: { fontFamily: 'monospace' },
          endAdornment: (
            <InputAdornment position="end">
              <Tooltip title="Copy">
                <IconButton aria-label={`Copy ${label.toLowerCase()}`} edge="end" onClick={copy}>
                  <ContentCopyIcon />
                </IconButton>
              </Tooltip>
            </InputAdornment>
          )
        }}
      />
      {note && <Alert severity="warning">{note}</Alert>}
    </Stack>
  );
};

export default OneTimeSecret;
