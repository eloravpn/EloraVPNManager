import { Box, Paper, Stack, Typography } from '@mui/material';
import { sanitizeTelegramHtml } from '../telegramHtml';

const SAMPLE_NAME = 'Ali';

const escapeHtml = (text) =>
  text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// Name is escaped first so a name like "<b>" can't inject markup.
// The code goes in first, as on the server: a name never gets searched for placeholders.
export const renderPreview = (message, withName) => {
  const name = withName ? escapeHtml(SAMPLE_NAME) : '';
  return message.split('{discount_code}').join('SAMPLE-CODE').split('{first_name}').join(name);
};

const Preview = ({ message, photoUrl, rows, withName }) => {
  const showPhoto = /^https?:\/\//.test(photoUrl || '');
  const html = sanitizeTelegramHtml(renderPreview(message, withName));
  const buttons = rows.filter((row) => row.length > 0);

  return (
    <Paper
      variant="outlined"
      sx={{ p: 2, bgcolor: '#e9f3fb', borderRadius: 2, maxWidth: 420, mx: 'auto' }}
    >
      {showPhoto && (
        <Box
          component="img"
          src={photoUrl}
          alt=""
          sx={{ width: '100%', borderRadius: 1, mb: 1, display: 'block' }}
        />
      )}
      {html ? (
        <Typography
          component="div"
          variant="body2"
          dir="auto"
          sx={{
            whiteSpace: 'normal',
            wordBreak: 'break-word',
            '& .tg-spoiler': {
              bgcolor: '#8e9298',
              color: 'transparent',
              borderRadius: 0.5,
              cursor: 'pointer',
              '&:hover': { color: 'inherit', bgcolor: 'transparent' }
            },
            '& blockquote': { borderLeft: '3px solid #4a90c2', m: 0, pl: 1 },
            '& pre': { whiteSpace: 'pre-wrap', m: 0 }
          }}
          dangerouslySetInnerHTML={{ __html: html }}
        />
      ) : (
        <Typography variant="body2" color="text.secondary">
          Your message will appear here
        </Typography>
      )}
      {buttons.length > 0 && (
        <Stack spacing={0.75} mt={1.5}>
          {buttons.map((row, i) => (
            <Stack key={i} direction="row" spacing={0.75}>
              {row.map((button, j) => (
                <Box
                  key={j}
                  dir="auto"
                  sx={{
                    flex: 1,
                    textAlign: 'center',
                    py: 0.75,
                    px: 1,
                    borderRadius: 1,
                    bgcolor: '#fff',
                    color: '#2481cc',
                    fontSize: 13,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap'
                  }}
                >
                  {button.text || '…'}
                </Box>
              ))}
            </Stack>
          ))}
        </Stack>
      )}
    </Paper>
  );
};

export default Preview;
