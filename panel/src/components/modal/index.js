import { forwardRef, useImperativeHandle, useState } from 'react';
import {
  Dialog,
  DialogContent,
  DialogTitle,
  Grid,
  IconButton,
  Typography,
  useMediaQuery
} from '@mui/material';
import { Close } from '@mui/icons-material';
import { useTheme } from '@mui/material/styles';
import Icon from '../icon';

const Modal = forwardRef(({ title, children, onBackClose, maxWidth, popup, icon }, ref) => {
  const [open, setOpen] = useState(false);
  const theme = useTheme();
  const fullScreen = useMediaQuery(theme.breakpoints.down('md'));

  // opened again while it fades out, the old content is still there: start with a new one
  const [opening, setOpening] = useState(0);

  // not the toggle: a second call while it fades out would open it again
  const close = () => setOpen(false);

  useImperativeHandle(ref, () => ({
    changeStatus() {
      if (!open) setOpening((number) => number + 1);
      setOpen(!open);
    },
    close
  }));

  return (
    <Dialog
      open={open}
      // onBackClose only guards the backdrop; Escape always closes, like the close button.
      onClose={(e, reason) => (onBackClose || reason === 'escapeKeyDown' ? close() : false)}
      maxWidth={maxWidth || 'md'}
      fullScreen={popup ? false : fullScreen}
      fullWidth
    >
      {title && (
        <DialogTitle
          sx={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between'
          }}
        >
          <Grid container alignItems="center" gap={1}>
            {!!icon && (
              <Icon size="35px" color="primary">
                {icon}
              </Icon>
            )}
            <Typography variant="h6" color="inherit" component="div">
              {title}
            </Typography>
          </Grid>
          <IconButton aria-label="close" onClick={close}>
            <Close />
          </IconButton>
        </DialogTitle>
      )}
      <DialogContent key={opening} dividers>
        {children}
      </DialogContent>
    </Dialog>
  );
});
Modal.defaultProps = {
  onBackClose: true
};
export default Modal;
