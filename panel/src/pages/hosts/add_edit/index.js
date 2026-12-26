import AddEdit from './AddEdit';
import Modal from 'components/modal';

const titleOf = (host) => {
  if (host?.id) return 'Edit host';
  return host?.copy_of ? 'Copy host' : 'New host';
};

const AddEditForm = ({ refrence, ...props }) => {
  return (
    <Modal
      ref={refrence}
      onBackClose={false}
      maxWidth="lg"
      icon="dns"
      title={titleOf(props.initial)}
    >
      <AddEdit refrence={refrence} {...props} />
    </Modal>
  );
};

export default AddEditForm;
