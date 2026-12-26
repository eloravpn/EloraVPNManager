import { useEffect, useState } from 'react';
import { Checkbox, DialogContentText, FormControlLabel, Stack } from '@mui/material';
import ErrorRoundedIcon from '@mui/icons-material/ErrorRounded';
import Modal from 'components/modal_v2';
import Button from 'components/button';

/**
 * It cannot be closed while `onDeleteLoading`. `consent`: a sentence to tick before the button
 * works, for a second question that a double click on the first must not answer.
 */
const Alert = ({
  refrence,
  onDelete,
  title,
  cancelBtn,
  onDeleteLabel,
  onDeleteLoading,
  consent
}) => {
  const [agreed, setAgreed] = useState(false);
  useEffect(() => setAgreed(false), [consent]);

  const handleDelete = (data) => {
    onDelete(data);
  };

  return (
    <>
      <Modal
        ref={refrence}
        locked={onDeleteLoading}
        dialogActions={
          <>
            <Button
              variant="text"
              color="inherit"
              disabled={onDeleteLoading}
              onClick={() => (cancelBtn ? cancelBtn() : refrence?.current?.close())}
            >
              Cancel
            </Button>
            {onDelete && (
              <Button
                variant="contained"
                color="error"
                isLoading={onDeleteLoading}
                disabled={Boolean(consent) && !agreed}
                onClick={(data) => handleDelete(data)}
              >
                {onDeleteLabel ? onDeleteLabel : 'Delete'}
              </Button>
            )}
          </>
        }
        popup={true}
        maxWidth={'sm'}
        title={
          <Stack direction="row" alignItems="center" spacing={1}>
            <ErrorRoundedIcon color="error" />
            <span>Are you sure?</span>
          </Stack>
        }
      >
        <DialogContentText>{title}</DialogContentText>
        {consent && (
          <FormControlLabel
            label={consent}
            control={
              // the button that had the focus is off now
              <Checkbox
                autoFocus
                checked={agreed}
                onChange={(evt) => setAgreed(evt.target.checked)}
              />
            }
          />
        )}
      </Modal>
    </>
  );
};

export default Alert;
