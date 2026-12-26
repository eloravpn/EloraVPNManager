import { memo } from 'react';
import {
  Box,
  Checkbox,
  FormControlLabel,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography
} from '@mui/material';
import Chip from 'components/chip';
import { flows, types } from 'pages/inbounds/add_edit/AddEdit';

// One row per x-ui inbound. `id` is Elora's, only a saved one has it. `saved` holds the
// name and flow it was loaded with. `touched`: the admin ticked or typed in it.

const typeName = (type) => types.find(({ id }) => id === type)?.name ?? type;
const titleOf = (type, port) => [typeName(type), port].filter(Boolean).join(' ');
const labelOf = (name, title) => (name ? `${name} (${title})` : title);

export const savedRow = (inbound) => {
  const { id, key, protocol, network, security, port, x_ui_state, links } = inbound;
  const saved = { remark: inbound.remark ?? '', flow: inbound.flow ?? null };
  return {
    id,
    key,
    type: protocol,
    network,
    security,
    port,
    ...saved,
    saved,
    ticked: true,
    missing: x_ui_state === 'missing',
    links: links.length,
    label: labelOf(saved.remark, titleOf(protocol, port))
  };
};

/** The rows after x-ui answered: what the admin ticked and typed stays.
 *
 * `copied`: the inbounds of the host that is copied. */
export const withFound = (rows, found, copied) => {
  const before = new Map(rows.map((row) => [row.key, row]));
  const keys = new Set(found.map(({ key }) => key));
  const now = found.map((item) => {
    const { key, protocol, port, available, can_flow } = item;
    const inXui = {
      key,
      type: protocol,
      network: item.network,
      security: item.security,
      port,
      available,
      can_flow,
      internal_only: item.internal_only,
      missing: false
    };
    const old = before.get(key);
    // another server may have another inbound under this id
    if (old && (old.id || (old.touched && old.type === protocol && old.port === port && available)))
      return { ...old, ...inXui };

    const title = titleOf(protocol, port);
    const name = item.remark.trim();
    const source =
      available && copied.find((i) => i.key === key && i.protocol === protocol && i.port === port);
    return {
      ...inXui,
      remark: (source && source.remark) || name || title,
      flow: source ? (can_flow && source.flow) || null : item.flow,
      copy_of: source ? source.id : undefined,
      ticked: Boolean(source),
      label: labelOf(name, title)
    };
  });
  const lost = rows
    .filter(({ key, id, ticked }) => !keys.has(key) && (id || ticked))
    .map((row) => ({ ...row, missing: true }));
  return [...now, ...lost];
};

const isAdded = ({ id, ticked, missing }) => !id && ticked && !missing;
const isEdited = ({ id, ticked, saved, remark, flow }) =>
  id && ticked && (remark !== saved.remark || flow !== saved.flow);

export const changesOf = (rows) => ({
  added: rows.filter(isAdded),
  edited: rows.filter(isEdited),
  removed: rows.filter(({ id, ticked }) => id && !ticked)
});

// a new one needs a connection to be ticked, not to stay so
const canTick = (row, ready) =>
  Boolean(row.id || (row.available && !row.missing && (ready || row.ticked)));

const noteOf = ({ id, missing, available, internal_only }) => {
  if (missing)
    return id ? 'Missing in x-ui, or cannot be read' : 'Missing in x-ui, will not be added';
  if (id) return '';
  if (!available) return 'Coming later';
  return internal_only ? 'Only on the server itself, its link starts hidden' : '';
};

// memo: each key typed in the form would draw up to 500 of them
const Row = memo(({ row, disabled, showErrors, onChange }) => {
  const { key, id, type, network, security, port, remark, flow, saved, ticked, label } = row;
  const note = noteOf(row);
  const nameless = showErrors && (isAdded(row) || isEdited(row)) && !remark.trim();
  return (
    <TableRow>
      <TableCell padding="checkbox">
        <Checkbox
          checked={ticked}
          disabled={disabled}
          inputProps={{ 'aria-label': label }}
          onChange={(evt) => onChange(key, { ticked: evt.target.checked })}
        />
      </TableCell>
      <TableCell>{typeName(type)}</TableCell>
      <TableCell>{network}</TableCell>
      <TableCell>{security && security !== 'none' ? security.toUpperCase() : ''}</TableCell>
      <TableCell>{port}</TableCell>
      <TableCell className="wide" data-label="Name">
        {id || row.available ? (
          <TextField
            id={`inbound-name-${key}`}
            size="small"
            fullWidth
            value={remark}
            disabled={!ticked}
            error={nameless}
            helperText={nameless && 'Enter a name'}
            inputProps={{ 'aria-label': `Name of ${label}`, maxLength: 128 }}
            onChange={(evt) => onChange(key, { remark: evt.target.value })}
          />
        ) : (
          <Box component="span" mr={1}>
            {remark}
          </Box>
        )}
        {note && (
          <Chip
            size="small"
            color={row.missing ? 'error' : 'secondary'}
            label={note}
            sx={{
              mx: 0,
              height: 'auto',
              minHeight: 24,
              '& .MuiChip-label': { whiteSpace: 'normal' }
            }}
          />
        )}
      </TableCell>
      <TableCell className="wide" data-label="Flow">
        {(row.can_flow || saved?.flow) && (
          <TextField
            id={`inbound-flow-${key}`}
            select
            size="small"
            fullWidth
            value={flow ?? ''}
            disabled={!ticked}
            SelectProps={{ native: true }}
            inputProps={{ 'aria-label': `Flow of ${label}` }}
            onChange={(evt) => onChange(key, { flow: evt.target.value || null })}
          >
            {flows.map(({ id: value, name }) => (
              <option key={name} value={value ?? ''}>
                {name}
              </option>
            ))}
          </TextField>
        )}
      </TableCell>
    </TableRow>
  );
});

// below the width where the dialog fills the screen, a row becomes a block with its own labels
const tableStyle = (theme) => ({
  '& td': { overflowWrap: 'anywhere' },
  '& .wide': { minWidth: 220 },
  [theme.breakpoints.down('md')]: {
    '&, & tbody, & td': { display: 'block' },
    '& thead': { display: 'none' },
    '& tr': {
      display: 'flex',
      flexWrap: 'wrap',
      alignItems: 'center',
      columnGap: 1.5,
      py: 1,
      borderBottom: 1,
      borderColor: 'divider'
    },
    '& td': { border: 0, p: 0, minWidth: 0 },
    '& td:empty': { display: 'none' },
    '& td.wide': { flex: '1 0 100%', minWidth: 0, mt: 1 },
    '& td[data-label]::before': {
      content: 'attr(data-label)',
      display: 'block',
      typography: 'caption',
      color: 'text.secondary'
    }
  }
});

const Picker = ({ rows, setRows, onChange, ready, showErrors }) => {
  const usable = rows.filter((row) => canTick(row, ready));
  const selected = usable.filter(({ ticked }) => ticked).length;
  const handleAll = () => {
    const ticked = selected < usable.length;
    setRows((all) =>
      all.map((row) => (canTick(row, ready) ? { ...row, ticked, touched: true } : row))
    );
  };

  return (
    <>
      <Stack direction="row" flexWrap="wrap" alignItems="center" columnGap={2}>
        <FormControlLabel
          label="Select all"
          control={
            <Checkbox
              checked={selected > 0 && selected === usable.length}
              indeterminate={selected > 0 && selected < usable.length}
              disabled={!usable.length}
              onChange={handleAll}
            />
          }
        />
        <Typography role="status">
          {selected} of {usable.length} selected
        </Typography>
      </Stack>
      <Table size="small" aria-label="Inbounds" sx={tableStyle}>
        <TableHead>
          <TableRow>
            <TableCell aria-label="Selected" />
            {['Type', 'Network', 'Security', 'Port', 'Name', 'Flow'].map((name) => (
              <TableCell key={name}>{name}</TableCell>
            ))}
          </TableRow>
        </TableHead>
        <TableBody>
          {rows.map((row) => (
            <Row
              key={row.key}
              row={row}
              disabled={!row.ticked && !canTick(row, ready)}
              showErrors={showErrors}
              onChange={onChange}
            />
          ))}
        </TableBody>
      </Table>
    </>
  );
};

export default Picker;
