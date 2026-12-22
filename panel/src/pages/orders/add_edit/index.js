import Modal from 'components/modal';
import AddEdit from './AddEdit';

const AddEditForm = ({ refrence, ...props }) => {
  const id = props.initial?.id;
  return (
    <Modal
      ref={refrence}
      onBackClose={false}
      maxWidth="sm"
      icon="shopping_cart"
      title={id ? `Edit order #${id}` : 'New order'}
    >
      <AddEdit refrence={refrence} {...props} />
    </Modal>
  );
};

export default AddEditForm;
