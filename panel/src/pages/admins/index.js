import { useRef, useState } from 'react';
import { useDispatch } from 'react-redux';
import { Box, Dialog, DialogActions, DialogContent, DialogTitle } from '@mui/material';
import { Add } from '@mui/icons-material';
import Button from 'components/button';
import ConfirmPassword from 'components/confirm_password';
import CustomGrid from 'components/grid_data';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import OneTimeSecret from 'components/one_time_secret';
import PageHeader from 'components/page_header';
import Tabs from 'components/tabs';
import TelegramLink from 'components/telegram_link';
import useMe from 'hooks/useMe';
import { Danger } from 'pages/components/alert';
import {
  createTelegramLink,
  removeTelegramLink,
  resetAdminPassword,
  updateAdmin
} from 'services/adminService';
import { loadMe } from 'store/action/me';
import Activity from './Activity';
import AddEditAdmin from './add_edit';
import columns from './columns';

const TABS = [
  { id: 'admins', name: 'Admins' },
  { id: 'activity', name: 'Activity' }
];

/** Holds what is shown once, so a click beside it does not close it. */
const Result = ({ title, children, onClose }) => (
  <Dialog open maxWidth="xs" fullWidth>
    <DialogTitle>{title}</DialogTitle>
    <DialogContent>
      <Box sx={{ pt: 1 }}>{children}</Box>
    </DialogContent>
    <DialogActions>
      <Button onClick={onClose}>Done</Button>
    </DialogActions>
  </Dialog>
);

const AdminList = ({ gridRef, form, setForm }) => {
  const me = useMe();
  const dispatch = useDispatch();
  const dangerRef = useRef();
  const [danger, setDanger] = useState(null);
  const [isRunning, setIsRunning] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const [secret, setSecret] = useState(null);
  const [link, setLink] = useState(null);

  const isSelf = (admin) => admin.id === me.id;

  const changed = (admin) => {
    gridRef.current?.refresh();
    // the menu and My profile show the same details
    if (isSelf(admin)) dispatch(loadMe()).catch(() => {});
  };

  const askDanger = (step) => {
    setDanger(step);
    dangerRef.current.open();
  };

  const run = (request, admin) =>
    request.then(() => changed(admin)).catch((err) => Http.error(err));

  const runDanger = () => {
    setIsRunning(true);
    run(danger.request(), danger.admin).finally(() => {
      setIsRunning(false);
      dangerRef.current?.close();
    });
  };

  const disable = ({ row }) =>
    askDanger({
      admin: row,
      title: `${row.username} is signed out at once and can no longer use the panel or the bot.`,
      label: 'Disable',
      request: () => updateAdmin(row.id, { enable: false })
    });

  const unlink = ({ row }) =>
    askDanger({
      admin: row,
      title: `${row.username} gets no more alerts from the bot and can no longer approve anything in it.`,
      label: 'Unlink',
      request: () => removeTelegramLink(row.id)
    });

  const resetPassword = ({ row }) =>
    setConfirm({
      title: `Reset the password of ${row.username}?`,
      text: 'Their old password stops working, they are signed out everywhere and their Telegram account is unlinked.',
      submitLabel: 'Reset password',
      onConfirm: (password) => resetAdminPassword(row.id, password).then(showPassword)
    });

  const askLink = ({ row }) =>
    setConfirm({
      title: `Link the Telegram of ${row.username}`,
      text: 'You get a link to send to them. It gives them the rights of this admin in the bot.',
      submitLabel: 'Create link',
      onConfirm: (password) =>
        createTelegramLink(password, row.id).then((created) => setLink({ ...created, admin: row }))
    });

  const showPassword = (result) => {
    setSecret(result);
    changed(result.admin);
  };

  const actions = [
    {
      name: 'Edit',
      icon: 'edit',
      color: 'primary',
      onClick: ({ row }) => setForm({ admin: row })
    },
    {
      name: 'Reset password',
      icon: 'key',
      color: 'primary',
      hidden: ({ row }) => isSelf(row),
      onClick: resetPassword
    },
    {
      name: 'Telegram link',
      icon: 'link',
      color: 'primary',
      hidden: ({ row }) => row.telegram_id || !row.enable || !me.telegram_available,
      onClick: askLink
    },
    {
      name: 'Enable',
      icon: 'check_circle',
      color: 'primary',
      hidden: ({ row }) => row.enable,
      onClick: ({ row }) => run(updateAdmin(row.id, { enable: true }), row)
    },
    {
      name: 'Unlink Telegram',
      icon: 'link_off',
      color: 'red',
      hidden: ({ row }) => !row.telegram_id,
      onClick: unlink
    },
    {
      name: 'Disable',
      icon: 'block',
      color: 'red',
      hidden: ({ row }) => !row.enable || isSelf(row),
      onClick: disable
    }
  ];

  return (
    <>
      <CustomGrid
        name="admins"
        url={`${api.admins}/`}
        refrence={gridRef}
        columns={columns}
        moreActions={actions}
        noSearch
        sortItem={[]}
        defaultSort={{ value: 'id', ASC: true }}
      />
      <AddEditAdmin
        open={Boolean(form)}
        admin={form?.admin}
        isSelf={Boolean(form?.admin && isSelf(form.admin))}
        onClose={() => setForm(null)}
        onCreated={(result) => {
          setForm(null);
          showPassword(result);
        }}
        onSaved={(admin) => {
          setForm(null);
          changed(admin);
        }}
      />
      <ConfirmPassword open={Boolean(confirm)} {...confirm} onClose={() => setConfirm(null)} />
      <Danger
        refrence={dangerRef}
        title={danger?.title}
        onDelete={runDanger}
        onDeleteLabel={danger?.label}
        onDeleteLoading={isRunning}
      />
      {secret && (
        <Result
          title={`Temporary password of ${secret.admin.username}`}
          onClose={() => setSecret(null)}
        >
          <OneTimeSecret
            label="Temporary password"
            value={secret.temporary_password}
            note={`It will not be shown again. Give it to ${secret.admin.username} in a safe way. They choose their own password when they sign in.`}
          />
        </Result>
      )}
      {link && (
        <Result
          title={`Telegram link of ${link.admin.username}`}
          onClose={() => {
            setLink(null);
            changed(link.admin);
          }}
        >
          <TelegramLink link={link} paymentBotUrl={me.payment_bot_url} />
        </Result>
      )}
    </>
  );
};

const Admins = () => {
  const gridRef = useRef();
  const [tab, setTab] = useState('admins');
  const [form, setForm] = useState(null);

  return (
    <>
      <PageHeader title="Admins">
        {tab === 'admins' && (
          <Button icon={<Add />} onClick={() => setForm({})}>
            Add admin
          </Button>
        )}
      </PageHeader>
      <Tabs
        name="admins-tabs"
        label="Admins and activity"
        panelId="admins-panel"
        value={tab}
        tabs={TABS}
        onChange={(event, value) => setTab(value)}
      />
      <Box role="tabpanel" id="admins-panel" aria-labelledby={`admins-panel-${tab}`}>
        {tab === 'admins' ? (
          <AdminList gridRef={gridRef} form={form} setForm={setForm} />
        ) : (
          <Activity />
        )}
      </Box>
    </>
  );
};

export default Admins;
