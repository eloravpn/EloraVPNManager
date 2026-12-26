import { forwardRef, useImperativeHandle, useRef, useState } from 'react';
import { Box, IconButton, List, ListItem, Stack, Typography } from '@mui/material';
import { Add, ContentCopy } from '@mui/icons-material';
import Button from 'components/button';
import Chip from 'components/chip';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';
import Modal from 'components/modal_v2';
import Notification from 'components/toast';
import Tooltip from 'components/tooltip';
import { Alert, Danger } from 'pages/components/alert';
import { linkState } from '../state';
import AddEdit from './AddEdit';

// old rows may hold null
const nameOf = (row) => row?.remark || 'No Name';

const copyPreview = async ({ preview }) => {
  try {
    // http pages have no clipboard, which throws here too
    await navigator.clipboard.writeText(preview);
    Notification.success('Link copied');
  } catch {
    Notification.danger('Could not copy the link. Select it by hand.');
  }
};

const LinkItem = ({ link, inbound, onEdit, onCopy, onDelete }) => {
  const { text, color } = linkState(link, inbound);
  return (
    <ListItem disableGutters divider sx={{ display: 'block', py: 2, overflowWrap: 'anywhere' }}>
      <Stack direction="row" alignItems="center" flexWrap="wrap" gap={1}>
        <Typography fontWeight={600}>
          <bdi>{nameOf(link)}</bdi>
        </Typography>
        <Chip size="small" color={color} label={text} sx={{ m: 0 }} />
      </Stack>
      <Typography variant="body2" color="text.secondary">
        {[`${link.address || 'No address'}:${link.port ?? ''}`, link.network, link.security]
          .filter(Boolean)
          .join(' · ')}
      </Typography>
      {link.type !== 'vless' && (
        <Typography variant="body2" color="error">
          Does not work today: sent to customers as VLESS.
        </Typography>
      )}
      {link.preview ? (
        <Stack direction="row" alignItems="center" gap={1} my={1}>
          <Typography component="code" variant="body2" fontFamily="monospace" minWidth={0} flex={1}>
            {link.preview}
          </Typography>
          <Tooltip title="Copy sample link">
            <IconButton
              aria-label={`Copy sample link of ${nameOf(link)}`}
              onClick={() => copyPreview(link)}
            >
              <ContentCopy />
            </IconButton>
          </Tooltip>
        </Stack>
      ) : (
        <Typography variant="body2" color="error">
          This link cannot be written. Check its settings.
        </Typography>
      )}
      <Stack direction="row" gap={1}>
        <Button
          size="small"
          variant="text"
          aria-label={`Edit ${nameOf(link)}`}
          onClick={() => onEdit(link)}
        >
          Edit
        </Button>
        <Button
          size="small"
          variant="text"
          aria-label={`Duplicate ${nameOf(link)}`}
          onClick={() => onCopy(link)}
        >
          Duplicate
        </Button>
        <Button
          size="small"
          variant="text"
          color="error"
          aria-label={`Delete ${nameOf(link)}`}
          onClick={() => onDelete(link)}
        >
          Delete
        </Button>
      </Stack>
    </ListItem>
  );
};

/** The links of one inbound. `onChange` gets every inbound whose links changed. */
const Links = forwardRef(({ onChange }, ref) => {
  const modalRef = useRef();
  const formRef = useRef();
  const copyRef = useRef();
  const deleteRef = useRef();
  const [inbound, setInbound] = useState(null);
  const [link, setLink] = useState(null);
  const [opened, setOpened] = useState(0);
  const [isWorking, setIsWorking] = useState(false);

  useImperativeHandle(ref, () => ({
    open(row) {
      setInbound(row);
      modalRef.current.open();
    }
  }));

  const openFor = (dialogRef) => (target) => {
    setLink(target);
    setOpened((count) => count + 1);
    dialogRef.current.open();
  };

  const reload = async (...ids) => {
    const answers = await Promise.allSettled(
      [...new Set(ids)].map((id) =>
        HttpService()
          .get(`${api.inbounds}/${id}`)
          .then(({ data }) => {
            onChange(data);
            // another inbound may be open by now
            setInbound((prev) => (prev.id === data.id ? data : prev));
          })
      )
    );
    if (answers.some(({ status }) => status === 'rejected'))
      Notification.danger('Saved, but the list could not be refreshed. Refresh the page.');
  };

  const run = (request, dialogRef) => {
    setIsWorking(true);
    request
      .then(() => {
        // null when the admin left the page meanwhile
        dialogRef.current?.close();
        return reload(link.inbound_id);
      })
      .catch((err) => Http.error(err))
      .finally(() => setIsWorking(false));
  };

  return (
    <>
      <Modal
        ref={modalRef}
        icon="link"
        title={
          <Box component="span" sx={{ overflowWrap: 'anywhere' }}>
            Links: <bdi>{inbound?.host.name}</bdi> / <bdi>{nameOf(inbound)}</bdi>
          </Box>
        }
        dialogActions={
          <Button icon={<Add />} onClick={() => openFor(formRef)(null)}>
            New link
          </Button>
        }
      >
        {inbound?.links.length ? (
          <>
            <Typography variant="body2" color="text.secondary">
              The links below are samples: each customer gets their own ID in them.
            </Typography>
            <List disablePadding>
              {inbound.links.map((item) => (
                <LinkItem
                  key={item.id}
                  link={item}
                  inbound={inbound}
                  onEdit={openFor(formRef)}
                  onCopy={openFor(copyRef)}
                  onDelete={openFor(deleteRef)}
                />
              ))}
            </List>
          </>
        ) : (
          <Typography>No links yet, so customers get nothing for this inbound.</Typography>
        )}
      </Modal>

      <Modal
        ref={formRef}
        onBackClose={false}
        maxWidth="lg"
        icon="link"
        title={`${link ? 'Edit' : 'New'} link`}
      >
        <AddEdit
          // a new form each time, also while the last one is still closing
          key={opened}
          initial={link}
          inboundId={inbound?.id}
          onCancel={() => formRef.current.close()}
          onSaved={(saved) => {
            formRef.current?.close();
            reload(inbound.id, saved.inbound_id);
          }}
        />
      </Modal>
      <Alert
        refrence={copyRef}
        onSubmit={() => run(HttpService().post(`${api.inboundLinks}/${link.id}/copy`), copyRef)}
        isLoadingSubmit={isWorking}
        title={`Make a duplicate of "${nameOf(link)}"?`}
      />
      <Danger
        refrence={deleteRef}
        onDelete={() => run(HttpService().delete(`${api.inboundLinks}/${link.id}`), deleteRef)}
        onDeleteLoading={isWorking}
        title={`Delete "${nameOf(link)}"? This can't be undone.`}
      />
    </>
  );
});

export default Links;
