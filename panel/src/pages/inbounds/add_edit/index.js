import AddEdit from './AddEdit';
import Modal from 'components/modal';

const AddEditForm = ({ refrence, ...props }) => {
  return (
    <Modal ref={refrence} onBackClose={false} maxWidth="lg" icon="input" title="Edit inbound">
      <AddEdit refrence={refrence} {...props} />
    </Modal>
  );
};

export default AddEditForm;
