import { DialogContentText, Stack } from '@mui/material';
import ErrorRoundedIcon from '@mui/icons-material/ErrorRounded';
import Modal from 'components/modal_v2';
import Button from 'components/button';

const Alert = ({ refrence, onDelete, title, cancelBtn, onDeleteLabel, onDeleteLoading }) => {
  const handleDelete = (data) => {
    onDelete(data);
  };

  return (
    <>
      <Modal
        ref={refrence}
        dialogActions={
          <>
            <Button
              variant="text"
              color="inherit"
              onClick={() => (cancelBtn ? cancelBtn() : refrence?.current?.close())}
            >
              Cancel
            </Button>
            {onDelete && (
              <Button
                variant="contained"
                color="error"
                isLoading={onDeleteLoading}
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
      </Modal>
    </>
  );
};

export default Alert;
