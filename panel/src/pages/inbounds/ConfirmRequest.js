import { forwardRef, useImperativeHandle, useRef, useState } from 'react';
import { Box } from '@mui/material';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import { Danger } from 'pages/components/alert';

export const ELORA_ONLY = {
  label: 'Remove from Elora only',
  consent: 'I understand that the accounts stay on the server'
};
const STAYS =
  'You can remove it from Elora only. Its accounts then stay on the server and may still work there.';

/**
 * Asks, then sends one request: `ref.open({ texts, label, method, url })`.
 * A delete that the server cannot clean offers to remove from Elora only.
 */
const ConfirmRequest = forwardRef(({ onDone }, ref) => {
  const modal = useRef();
  const [question, setQuestion] = useState({});
  const [isLoading, setIsLoading] = useState(false);

  const ask = (next) => {
    setQuestion(next);
    setIsLoading(false);
    modal.current.open();
  };
  useImperativeHandle(ref, () => ({ open: ask }));

  const send = () => {
    const { method, url, config } = question;
    // after a success it stays so: the dialog is still fading out
    setIsLoading(true);
    HttpService()
      [method](...(config ? [url, config] : [url]))
      .then(() => {
        // no dialog any more when the admin left the page meanwhile
        modal.current?.close();
        onDone();
      })
      .catch((err) => {
        const { code, message } = err?.response?.data?.detail ?? {};
        if (code !== 'accounts_not_removed' || !modal.current) {
          setIsLoading(false);
          Http.error(err);
          return;
        }
        ask({
          texts: [message, STAYS],
          ...ELORA_ONLY,
          method,
          url,
          config: { params: { elora_only: true } }
        });
      });
  };

  return (
    <Danger
      refrence={modal}
      onDelete={send}
      onDeleteLoading={isLoading}
      onDeleteLabel={question.label}
      consent={question.consent}
      title={question.texts?.map((text) => (
        <Box key={text} component="span" display="block" mb={1} sx={{ overflowWrap: 'anywhere' }}>
          {text}
        </Box>
      ))}
    />
  );
});

export default ConfirmRequest;
