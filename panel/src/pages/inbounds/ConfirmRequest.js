import { forwardRef, useImperativeHandle, useRef, useState } from 'react';
import { Box } from '@mui/material';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import { Danger } from 'pages/components/alert';

const STAYS =
  'You can remove it from Elora only. Its accounts then stay on the server and may still work there.';

/**
 * Asks, then sends one request: `ref.open({ texts, label, method, url })`.
 * A delete that the server cannot clean offers to remove from Elora only.
 */
const ConfirmRequest = forwardRef(({ onDone }, ref) => {
  const modal = useRef();
  // an answer may come after the dialog was closed and another question asked
  const asked = useRef();
  const [question, setQuestion] = useState({});
  const [isLoading, setIsLoading] = useState(false);

  const ask = (next) => {
    asked.current = next;
    setQuestion(next);
    modal.current.open();
  };
  useImperativeHandle(ref, () => ({ open: ask }));

  const send = () => {
    const sent = question;
    const { method, url, config } = sent;
    setIsLoading(true);
    HttpService()
      [method](...(config ? [url, config] : [url]))
      .then(() => {
        // no dialog any more when the admin left the page meanwhile
        if (asked.current === sent) modal.current?.close();
        onDone();
      })
      .catch((err) => {
        const { code, message } = err?.response?.data?.detail ?? {};
        if (code !== 'accounts_not_removed' || asked.current !== sent || !modal.current) {
          Http.error(err);
          return;
        }
        ask({
          texts: [message, STAYS],
          label: 'Remove from Elora only',
          method,
          url,
          config: { params: { elora_only: true } }
        });
      })
      .finally(() => setIsLoading(false));
  };

  return (
    <Danger
      refrence={modal}
      onDelete={send}
      onDeleteLoading={isLoading}
      onDeleteLabel={question.label}
      title={question.texts?.map((text) => (
        <Box key={text} component="span" display="block" mb={1} sx={{ overflowWrap: 'anywhere' }}>
          {text}
        </Box>
      ))}
    />
  );
});

export default ConfirmRequest;
