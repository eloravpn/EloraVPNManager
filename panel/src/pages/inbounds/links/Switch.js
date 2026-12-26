import { forwardRef, useImperativeHandle, useRef, useState } from 'react';
import { List, ListItem, Stack, Typography } from '@mui/material';
import Button from 'components/button';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';
import Loading from 'components/loading';
import Modal from 'components/modal_v2';
import Notification from 'components/toast';

const URL = `${api.inboundLinks}/switch`;
const LABELS = {
  remark: 'Name',
  address: 'Address',
  port: 'Port',
  network: 'Network',
  security: 'Security',
  sni: 'SNI',
  host: 'Request Host',
  path: 'Path',
  finger_print: 'Finger Print',
  alpns: 'ALPN',
  pbk: 'Public key',
  sid: 'Short ID',
  spx: 'SpiderX'
};
const count = (number) => `${number} link${number === 1 ? '' : 's'}`;

const Sample = ({ label, text }) => (
  <>
    <Typography variant="caption" color="text.secondary">
      {label}
    </Typography>
    <Typography component="code" display="block" variant="body2" fontFamily="monospace">
      {text || 'This link cannot be written.'}
    </Typography>
  </>
);

const Item = ({ name, inbound, old, new: next, problem, kept }) => (
  <ListItem disableGutters divider sx={{ display: 'block', py: 2, overflowWrap: 'anywhere' }}>
    <Typography fontWeight={600}>
      <bdi>{inbound || 'No Name'}</bdi> / <bdi>{name || 'No Name'}</bdi>
    </Typography>
    {problem ? (
      <Typography variant="body2" color="error">
        Stays as it is. {problem}
      </Typography>
    ) : (
      <Stack gap={0.5}>
        <Sample label="Now" text={old} />
        <Sample label="After" text={next} />
        <Typography variant="body2" color="text.secondary">
          {Object.keys(kept).length
            ? `Stays as the link's own value: ${Object.entries(kept)
                .map(([field, value]) => `${LABELS[field] ?? field} ${value}`)
                .join(' · ')}`
            : 'Every value comes from x-ui.'}
        </Typography>
      </Stack>
    )}
  </ListItem>
);

/** Shows how pinned links change when they follow x-ui, then switches them. */
const SwitchLinks = forwardRef(({ onSwitched }, ref) => {
  const modalRef = useRef();
  // an answer for a dialog that was opened again meanwhile is too old
  const opened = useRef(0);
  const [target, setTarget] = useState(null);
  const [links, setLinks] = useState(null);
  const [isSwitching, setIsSwitching] = useState(false);

  const load = (params) => {
    const turn = ++opened.current;
    setLinks(null);
    return HttpService()
      .get(URL, { params })
      .then(({ data }) => {
        if (turn === opened.current) setLinks(data.links);
      })
      .catch((err) => {
        if (turn !== opened.current) return;
        Http.error(err);
        modalRef.current?.close();
      });
  };

  useImperativeHandle(ref, () => ({
    /** `params`: { link_id } or { host_id } */
    open(params) {
      setTarget(params);
      modalRef.current.open();
      load(params);
    }
  }));

  const ready = (links ?? []).filter(({ problem }) => !problem);

  const handleSwitch = () => {
    setIsSwitching(true);
    HttpService()
      .post(URL, { links: ready.map(({ id, new: next }) => ({ id, new: next })) })
      .then(({ data }) => {
        Notification.success(`Switched ${count(data.switched)}`);
        modalRef.current?.close();
        onSwitched?.();
      })
      .catch((err) => {
        Http.error(err);
        // the links shown here are no longer right
        if (err.response?.status === 409) load(target);
      })
      .finally(() => setIsSwitching(false));
  };

  return (
    <Modal
      ref={modalRef}
      onBackClose={false}
      icon="sync"
      title="Switch links to x-ui"
      dialogActions={
        ready.length > 0 && (
          <Button isLoading={isSwitching} onClick={handleSwitch}>
            Switch {count(ready.length)}
          </Button>
        )
      }
    >
      {!links && <Loading size={35} />}
      {links?.length === 0 && <Typography>Every link follows x-ui already.</Typography>}
      {links?.length > 0 && (
        <>
          <Typography variant="body2" color="text.secondary">
            Customers get the new link the next time their app updates the subscription. Compare the
            samples first: this cannot be undone.
          </Typography>
          <List disablePadding>
            {links.map((link) => (
              <Item key={link.id} {...link} />
            ))}
          </List>
        </>
      )}
    </Modal>
  );
});

export default SwitchLinks;
