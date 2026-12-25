import { useState } from 'react';
import {
  Alert,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  Stack,
  TextField
} from '@mui/material';
import Button from 'components/button';
import Http from 'components/httpService/Http';
import { passwordError } from 'utils/passwordError';

// Mounted only while the dialog is open, so the typed password does not stay in memory.
const PasswordStep = ({ title, text, submitLabel, onConfirm, onClose }) => {
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const submit = (e) => {
    e.preventDefault();
    // a form inside another form's dialog must not submit both
    e.stopPropagation();
    if (!password) {
      setError('Enter your password');
      return;
    }
    setError('');
    setSaving(true);
    onConfirm(password)
      .then(onClose)
      .catch((err) => {
        setSaving(false);
        const known = passwordError(err);
        if (known) setError(known);
        else Http.error(err);
      });
  };

  return (
    <form onSubmit={submit} noValidate>
      <DialogTitle>{title}</DialogTitle>
      <DialogContent>
        <Stack spacing={2}>
          {text && <DialogContentText>{text}</DialogContentText>}
          {error && (
            <Alert severity="error" role="alert">
              {error}
            </Alert>
          )}
          <TextField
            id="confirm-password"
            label="Your password"
            type="password"
            autoComplete="current-password"
            autoFocus
            fullWidth
            margin="dense"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button variant="text" color="inherit" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" isLoading={saving}>
          {submitLabel}
        </Button>
      </DialogActions>
    </form>
  );
};

/**
 * Asks for the signed-in admin's own password. `onConfirm(password)` returns a promise; when it
 * is refused, the dialog stays open and says why.
 */
const ConfirmPassword = ({ open, onClose, submitLabel = 'Confirm', ...props }) => (
  <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth>
    <PasswordStep onClose={onClose} submitLabel={submitLabel} {...props} />
  </Dialog>
);

export default ConfirmPassword;
