import Modal from 'components/modal';
import View from './View';

const Information = ({ refrence, ...props }) => {
  return (
    <Modal
      ref={refrence}
      onBackClose={false}
      maxWidth="sm"
      icon="notifications"
      title={`Notification #${props?.initial?.id}`}
    >
      <View refrence={refrence} {...props} />
    </Modal>
  );
};

export default Information;
