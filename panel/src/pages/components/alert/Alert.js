import { DialogContentText } from '@mui/material';
import Button from 'components/button';
import Modal from 'components/modal_v2';

const Alert = ({
  refrence,
  heading = 'Please confirm',
  title,
  cancelBtn,
  onSubmit,
  isLoadingSubmit,
  onSubmitLabel,
  children,
  hideCancel
}) => {
  const handleSubmit = (data) => {
    onSubmit(data);
  };

  return (
    <>
      <Modal
        dialogActions={
          <>
            {!hideCancel && (
              <Button
                variant="text"
                color="inherit"
                onClick={() => (cancelBtn ? cancelBtn() : refrence?.current?.close())}
              >
                Cancel
              </Button>
            )}
            {onSubmit && (
              <Button
                color="primary"
                variant="contained"
                isLoading={isLoadingSubmit}
                onClick={(data) => handleSubmit(data)}
              >
                {onSubmitLabel ? onSubmitLabel : 'Confirm'}
              </Button>
            )}
          </>
        }
        popup={true}
        ref={refrence}
        maxWidth={'sm'}
        title={heading}
      >
        <DialogContentText>{children || title}</DialogContentText>
      </Modal>
    </>
  );
};

export default Alert;
