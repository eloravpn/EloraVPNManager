import { useEffect, useRef, useState } from 'react';
import { useDispatch } from 'react-redux';
import { Alert, Stack, Typography } from '@mui/material';
import Button from 'components/button';
import ConfirmPassword from 'components/confirm_password';
import Http from 'components/httpService/Http';
import TelegramLink from 'components/telegram_link';
import useMe from 'hooks/useMe';
import { Danger } from 'pages/components/alert';
import { createTelegramLink, removeTelegramLink } from 'services/adminService';
import { loadMe, setMe } from 'store/action/me';
import { parseServerTime } from 'utils';

const CHECK_EVERY_MS = 5000;

const Telegram = () => {
  const { telegram_id, telegram_username, telegram_available, payment_bot_url } = useMe();
  const dispatch = useDispatch();
  const unlinkRef = useRef();
  const [asking, setAsking] = useState(false);
  const [link, setLink] = useState(null);
  const [expired, setExpired] = useState(false);
  const [unlinking, setUnlinking] = useState(false);

  // The link is used in Telegram, so only the server knows when.
  useEffect(() => {
    if (!link) return undefined;
    if (telegram_id) {
      setLink(null);
      return undefined;
    }
    const timer = setInterval(() => {
      if (parseServerTime(link.expires_at).valueOf() <= Date.now()) {
        setLink(null);
        setExpired(true);
      } else {
        dispatch(loadMe()).catch(() => {});
      }
    }, CHECK_EVERY_MS);
    return () => clearInterval(timer);
  }, [link, telegram_id, dispatch]);

  const create = (password) =>
    createTelegramLink(password).then((created) => {
      setExpired(false);
      setLink(created);
    });

  const unlink = () => {
    setUnlinking(true);
    removeTelegramLink()
      .then((me) => dispatch(setMe(me)))
      .catch((err) => Http.error(err))
      .finally(() => setUnlinking(false));
  };

  if (telegram_id) {
    return (
      <Stack spacing={2} alignItems="flex-start">
        <Typography>
          Linked to{' '}
          <b>{telegram_username ? `@${telegram_username}` : `Telegram ID ${telegram_id}`}</b>
        </Typography>
        <Button variant="outlined" color="error" onClick={() => unlinkRef.current.open()}>
          Unlink
        </Button>
        <Danger
          refrence={unlinkRef}
          title="The bot stops sending you alerts, and you can no longer approve anything in it."
          onDelete={unlink}
          onDeleteLabel="Unlink"
          onDeleteLoading={unlinking}
        />
      </Stack>
    );
  }
  if (!telegram_available) {
    return (
      <Alert severity="info">
        The Telegram bot is not set up. An owner can do that in Settings, Telegram Bot.
      </Alert>
    );
  }
  if (link) return <TelegramLink link={link} paymentBotUrl={payment_bot_url} />;
  return (
    <Stack spacing={2} alignItems="flex-start">
      {expired && <Alert severity="warning">The link has expired. Create a new one.</Alert>}
      <Typography>
        Link your Telegram to get alerts from the bot, and to approve payments and messages there.
      </Typography>
      <Button onClick={() => setAsking(true)}>Link Telegram</Button>
      <ConfirmPassword
        open={asking}
        title="Link Telegram"
        submitLabel="Create link"
        onConfirm={create}
        onClose={() => setAsking(false)}
      />
    </Stack>
  );
};

export default Telegram;
