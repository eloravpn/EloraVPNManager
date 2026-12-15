import { useRef } from 'react';
import { Button as MuiButton, Stack, TextField, Typography } from '@mui/material';
import { wrapSelection } from '../telegramHtml';

const TOOLS = [
  { label: 'B', title: 'Bold (Ctrl+B)', open: '<b>', close: '</b>', sx: { fontWeight: 700 } },
  { label: 'I', title: 'Italic (Ctrl+I)', open: '<i>', close: '</i>', sx: { fontStyle: 'italic' } },
  {
    label: 'U',
    title: 'Underline (Ctrl+U)',
    open: '<u>',
    close: '</u>',
    sx: { textDecoration: 'underline' }
  },
  { label: 'Spoiler', title: 'Spoiler', open: '<tg-spoiler>', close: '</tg-spoiler>' },
  { label: 'Code', title: 'Inline code', open: '<code>', close: '</code>' }
];

const SHORTCUTS = { b: TOOLS[0], i: TOOLS[1], u: TOOLS[2] };

const Editor = ({
  message,
  onMessageChange,
  length,
  limit,
  photoUrl,
  onPhotoUrlChange,
  photoError,
  areaRef: outerRef,
  extraToken,
  hidePhoto = false,
  extraTokens = []
}) => {
  const ownRef = useRef(null);
  const areaRef = outerRef || ownRef;

  // Replace the selection, then put the selection back once React has
  // rendered the new text (a plain setState would drop the cursor to the end).
  const applyTool = (tool) => {
    const area = areaRef.current;
    const start = area.selectionStart;
    const end = area.selectionEnd;
    const next = wrapSelection(message, start, end, tool.open, tool.close);
    onMessageChange(next.text);
    requestAnimationFrame(() => {
      area.focus();
      area.setSelectionRange(next.start, next.end);
    });
  };

  const insertPlaceholder = (token = '{first_name}') => {
    const area = areaRef.current;
    const start = area.selectionStart;
    onMessageChange(message.slice(0, start) + token + message.slice(area.selectionEnd));
    requestAnimationFrame(() => {
      area.focus();
      area.setSelectionRange(start + token.length, start + token.length);
    });
  };

  const onKeyDown = (event) => {
    if (!(event.ctrlKey || event.metaKey)) return;
    const tool = SHORTCUTS[event.key.toLowerCase()];
    if (!tool) return;
    event.preventDefault();
    applyTool(tool);
  };

  const over = length > limit;

  return (
    <Stack spacing={2}>
      <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap">
        {TOOLS.map((tool) => (
          <MuiButton
            key={tool.label}
            size="small"
            variant="outlined"
            title={tool.title}
            aria-label={tool.title}
            onClick={() => applyTool(tool)}
            sx={{ minWidth: 0, textTransform: 'none', ...tool.sx }}
          >
            {tool.label}
          </MuiButton>
        ))}
        <MuiButton
          size="small"
          variant="outlined"
          onClick={() => insertPlaceholder()}
          sx={{ textTransform: 'none' }}
        >
          {'{first_name}'}
        </MuiButton>
        {extraTokens.map((token) => (
          <MuiButton
            key={token}
            size="small"
            variant="outlined"
            onClick={() => insertPlaceholder(token)}
            sx={{ textTransform: 'none' }}
          >
            {token}
          </MuiButton>
        ))}
        {extraToken && (
          <MuiButton
            size="small"
            variant="outlined"
            onClick={() => insertPlaceholder(extraToken)}
            sx={{ textTransform: 'none' }}
          >
            {extraToken}
          </MuiButton>
        )}
      </Stack>
      <TextField
        inputRef={areaRef}
        multiline
        minRows={8}
        label="Message"
        value={message}
        onChange={(e) => onMessageChange(e.target.value)}
        onKeyDown={onKeyDown}
        inputProps={{ dir: 'auto' }}
        error={over}
        helperText={
          <Typography component="span" variant="caption" color={over ? 'error' : 'text.secondary'}>
            {`${length} / ${limit} characters`}
          </Typography>
        }
        fullWidth
      />
      {!hidePhoto && (
        <TextField
          label="Photo URL (optional)"
          value={photoUrl}
          onChange={(e) => onPhotoUrlChange(e.target.value)}
          error={Boolean(photoError)}
          helperText={photoError || 'Leave empty for a text-only message'}
          fullWidth
        />
      )}
    </Stack>
  );
};

export default Editor;
