import AddEdit from './AddEdit';
import Modal from 'components/modal';

const AddEditForm = ({ refrence, ...props }) => {
  return (
    <Modal
      ref={refrence}
      onBackClose={false}
      maxWidth="lg"
      icon="person"
      title={`${props?.initial?.id ? 'Edit' : 'New'} user`}
    >
      <AddEdit refrence={refrence} {...props} />
    </Modal>
  );
};

export default AddEditForm;
