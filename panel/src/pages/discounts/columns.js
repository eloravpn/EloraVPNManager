import { Stack, Typography } from '@mui/material';
import Chip from 'components/chip';
import { discountLabel, offerState, statusLabel } from './discountFormat';

const COLORS = {
  active: 'success',
  scheduled: 'info',
  ended: 'default',
  used_up: 'default',
  paused: 'warning'
};

const compact = (n) => {
  const value = Number(n) || 0;
  if (value >= 1e6) return `${Number((value / 1e6).toFixed(1))}M`;
  if (value >= 1e3) return `${Number((value / 1e3).toFixed(1))}k`;
  return String(value);
};

const renderName = ({ row }) => (
  <Typography variant="body2" fontWeight={500} noWrap>
    {row.name}
  </Typography>
);

const renderCode = ({ row }) =>
  row.kind === 'personal' ? (
    <Typography variant="body2" color="text.secondary">
      Personal
    </Typography>
  ) : (
    <Typography variant="body2" sx={{ fontFamily: 'monospace' }}>
      {row.code}
    </Typography>
  );

const renderUses = ({ row }) => (
  <Stack minWidth={0}>
    <Typography variant="body2" sx={{ fontVariantNumeric: 'tabular-nums' }}>
      {row.max_uses ? `${row.uses}/${row.max_uses}` : row.uses}
    </Typography>
  </Stack>
);

const renderStatus = ({ row }) => (
  <Chip size="small" color={COLORS[offerState(row)]} label={statusLabel(row)} />
);

export const discountColumns = [
  { field: 'name', headerName: 'Name', renderCell: renderName, minWidth: 140 },
  { field: 'code', headerName: 'Code', renderCell: renderCode, minWidth: 120, sortable: false },
  {
    field: 'discount_value',
    headerName: 'Discount',
    renderCell: ({ row }) => discountLabel(row),
    minWidth: 130,
    sortable: false
  },
  { field: 'uses', headerName: 'Uses', renderCell: renderUses, minWidth: 90, sortable: false },
  {
    field: 'sales',
    headerName: 'Sales (Toman)',
    renderCell: ({ row }) => compact(row.sales),
    minWidth: 120,
    sortable: false,
    align: 'right',
    headerAlign: 'right'
  },
  {
    field: 'cost',
    headerName: 'Cost (Toman)',
    renderCell: ({ row }) => compact(row.cost),
    minWidth: 120,
    sortable: false,
    align: 'right',
    headerAlign: 'right'
  },
  {
    field: 'status',
    headerName: 'Status',
    renderCell: renderStatus,
    minWidth: 130,
    sortable: false
  }
];
