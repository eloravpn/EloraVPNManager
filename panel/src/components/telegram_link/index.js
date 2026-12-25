import { Link, Stack, Typography } from '@mui/material';
import OneTimeSecret from 'components/one_time_secret';
import { showMoment } from 'utils/moments';

/** A new link, for the admin who opens it in Telegram. */
const TelegramLink = ({ link, paymentBotUrl }) => (
  <Stack spacing={2}>
    <OneTimeSecret
      label="Link"
      value={link.url}
      note={`The link works once, until ${showMoment(link.expires_at)}. Whoever opens it gets this admin's rights in the bot.`}
    />
    <Link href={link.url} target="_blank" rel="noopener noreferrer">
      Open in Telegram
    </Link>
    {paymentBotUrl && (
      <Typography variant="body2" color="text.secondary">
        Payment receipts come from another bot. Open{' '}
        <Link href={paymentBotUrl} target="_blank" rel="noopener noreferrer">
          the payment bot
        </Link>{' '}
        too and press Start.
      </Typography>
    )}
  </Stack>
);

export default TelegramLink;
