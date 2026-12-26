import { forwardRef, useImperativeHandle, useRef, useState } from 'react';
import Modal from 'components/modal_v2';
import Button from 'components/button';
import Steps, { runCheck } from './Steps';

const HostCheckDialog = forwardRef((props, ref) => {
  const modalRef = useRef();
  const request = useRef();
  const latest = useRef(0);
  const [state, setState] = useState({});

  // only the latest run may answer, so one that was closed or repeated is ignored
  const start = () => {
    const { url, body, hostName } = request.current;
    const id = ++latest.current;
    setState({ hostName, loading: true });
    runCheck(url, body).then(({ steps, error }) => {
      if (id === latest.current) setState({ hostName, steps, error });
    });
  };

  useImperativeHandle(ref, () => ({
    run(url, body, hostName) {
      request.current = { url, body, hostName };
      modalRef.current.open();
      start();
    }
  }));

  return (
    <Modal
      ref={modalRef}
      title="Connection test"
      maxWidth="sm"
      dialogActions={
        <Button onClick={start} disabled={state.loading}>
          Test again
        </Button>
      }
    >
      <Steps {...state} />
    </Modal>
  );
});

export default HostCheckDialog;
