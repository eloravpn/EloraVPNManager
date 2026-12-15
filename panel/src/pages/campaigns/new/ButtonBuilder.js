import {
  Alert,
  Box,
  Button,
  IconButton,
  MenuItem,
  Stack,
  TextField,
  Tooltip,
  Typography
} from '@mui/material';
import { ArrowDownward, ArrowUpward, Close } from '@mui/icons-material';
import {
  ACTIONS,
  USE_CODE_ACTION,
  MAX_PER_ROW,
  buttonError,
  canAddButton,
  canAddRow
} from '../keyboardBuilder';

const emptyButton = { text: '', action: 'main_menu', serviceId: null, url: '' };

const ButtonBuilder = ({ rows, onChange, services, servicesLoading, hasOffer }) => {
  const setRows = (next) => onChange(next);

  const updateButton = (r, c, patch) => {
    const next = rows.map((row) => row.slice());
    next[r][c] = { ...next[r][c], ...patch };
    if (patch.action && patch.action !== 'link') next[r][c].url = '';
    if (patch.action && patch.action !== 'buy_service') next[r][c].serviceId = null;
    if (patch.action) delete next[r][c].unknown;
    setRows(next);
  };

  const removeButton = (r, c) => {
    const next = rows.map((row) => row.slice());
    next[r].splice(c, 1);
    setRows(next.filter((row) => row.length > 0));
  };

  const addButton = (r) => {
    const next = rows.map((row) => row.slice());
    next[r].push({ ...emptyButton });
    setRows(next);
  };

  const addRow = () => setRows([...rows, [{ ...emptyButton }]]);

  const moveRow = (r, dir) => {
    const target = r + dir;
    if (target < 0 || target >= rows.length) return;
    const next = rows.slice();
    [next[r], next[target]] = [next[target], next[r]];
    setRows(next);
  };

  const moveButton = (r, c, dir) => {
    const target = c + dir;
    const row = rows[r];
    if (target < 0 || target >= row.length) return;
    const next = rows.map((x) => x.slice());
    [next[r][c], next[r][target]] = [next[r][target], next[r][c]];
    setRows(next);
  };

  return (
    <Stack spacing={1.5}>
      <Typography variant="subtitle2">Buttons</Typography>
      {rows.length === 0 && (
        <Typography variant="body2" color="text.secondary">
          No buttons. Add a row to attach buttons to the message.
        </Typography>
      )}
      {rows.map((row, r) => (
        <Box key={r} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, p: 1.5 }}>
          <Stack direction="row" justifyContent="space-between" alignItems="center" mb={1}>
            <Typography variant="body2" color="text.secondary">
              Row {r + 1}
            </Typography>
            <Stack direction="row">
              <IconButton
                aria-label={`Move row ${r + 1} up`}
                size="small"
                onClick={() => moveRow(r, -1)}
                disabled={r === 0}
              >
                <ArrowUpward fontSize="small" />
              </IconButton>
              <IconButton
                aria-label={`Move row ${r + 1} down`}
                size="small"
                onClick={() => moveRow(r, 1)}
                disabled={r === rows.length - 1}
              >
                <ArrowDownward fontSize="small" />
              </IconButton>
            </Stack>
          </Stack>
          <Stack spacing={1.5}>
            {row.map((button, c) => {
              const error = buttonError(button);
              return (
                <Box
                  key={c}
                  sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'flex-start' }}
                >
                  <TextField
                    size="small"
                    label="Text"
                    value={button.text}
                    onChange={(e) => updateButton(r, c, { text: e.target.value })}
                    inputProps={{ dir: 'auto', maxLength: 64 }}
                    sx={{ flex: '1 1 140px' }}
                  />
                  <TextField
                    select
                    size="small"
                    label="Action"
                    value={button.action}
                    onChange={(e) => updateButton(r, c, { action: e.target.value })}
                    sx={{ flex: '1 1 160px' }}
                  >
                    {(hasOffer ? [...ACTIONS, USE_CODE_ACTION] : ACTIONS).map((a) => (
                      <MenuItem key={a.id} value={a.id}>
                        {a.label}
                      </MenuItem>
                    ))}
                    {button.unknown && (
                      <MenuItem value="link" disabled>
                        Unknown action (pick one)
                      </MenuItem>
                    )}
                  </TextField>
                  {button.action === 'buy_service' && (
                    <TextField
                      select
                      size="small"
                      label="Service"
                      value={button.serviceId ?? ''}
                      disabled={servicesLoading}
                      onChange={(e) => updateButton(r, c, { serviceId: Number(e.target.value) })}
                      sx={{ flex: '1 1 200px' }}
                    >
                      {services.map((s) => (
                        <MenuItem key={s.id} value={s.id}>
                          {s.label}
                        </MenuItem>
                      ))}
                    </TextField>
                  )}
                  {button.action === 'link' && (
                    <TextField
                      size="small"
                      label="URL"
                      value={button.url}
                      onChange={(e) => updateButton(r, c, { url: e.target.value })}
                      inputProps={{ dir: 'ltr' }}
                      sx={{ flex: '1 1 200px' }}
                    />
                  )}
                  <Stack direction="row" alignItems="center">
                    <IconButton
                      aria-label={`Move button ${c + 1} left`}
                      size="small"
                      onClick={() => moveButton(r, c, -1)}
                      disabled={c === 0}
                    >
                      <ArrowUpward fontSize="small" sx={{ transform: 'rotate(-90deg)' }} />
                    </IconButton>
                    <IconButton
                      aria-label={`Move button ${c + 1} right`}
                      size="small"
                      onClick={() => moveButton(r, c, 1)}
                      disabled={c === row.length - 1}
                    >
                      <ArrowDownward fontSize="small" sx={{ transform: 'rotate(-90deg)' }} />
                    </IconButton>
                    <Tooltip title="Remove button">
                      <IconButton
                        aria-label={`Remove button ${c + 1}`}
                        size="small"
                        onClick={() => removeButton(r, c)}
                      >
                        <Close fontSize="small" />
                      </IconButton>
                    </Tooltip>
                  </Stack>
                  {error && (
                    <Typography variant="caption" color="error" sx={{ width: '100%' }}>
                      {error}
                    </Typography>
                  )}
                </Box>
              );
            })}
          </Stack>
          <Stack direction="row" spacing={1} mt={1.5}>
            <Button
              variant="outlined"
              size="small"
              onClick={() => addButton(r)}
              disabled={!canAddButton(rows, r)}
            >
              Add button
            </Button>
            {row.length >= MAX_PER_ROW && (
              <Typography variant="caption" color="text.secondary" alignSelf="center">
                Row is full
              </Typography>
            )}
          </Stack>
        </Box>
      ))}
      <Box>
        <Button variant="outlined" onClick={addRow} disabled={!canAddRow(rows)}>
          Add row
        </Button>
      </Box>
      {rows.some((row) => row.some((b) => b.unknown)) && (
        <Alert severity="warning">
          Some buttons use an action this editor does not know. Pick a new action for them before
          sending.
        </Alert>
      )}
    </Stack>
  );
};

export default ButtonBuilder;
