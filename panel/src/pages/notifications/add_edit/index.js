import Modal from 'components/modal';
import AddEdit from './AddEdit';

const AddEditForm = ({ refrence, ...props }) => {
  return (
    <Modal
      ref={refrence}
      onBackClose={false}
      maxWidth="sm"
      icon="notifications"
      title={`${props?.initial?.id ? 'Edit' : 'New'} notification`}
    >
      <AddEdit refrence={refrence} {...props} />
    </Modal>
  );
};

export default AddEditForm;
