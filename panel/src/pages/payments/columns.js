import { NotInterested, TaskAlt } from '@mui/icons-material';
import { Stack, Typography } from '@mui/material';
import { parseServerTime } from 'pages/discounts/discountFormat';
import { getDayPersian } from 'utils';

const renderVerify = ({ row }) => (
  <Stack direction="row" alignItems="center" spacing={0.5} minWidth={0}>
    {row.verify ? <TaskAlt color="primary" /> : <NotInterested color="error" />}
    {row.verified_by && (
      <Stack minWidth={0}>
        <Typography variant="body2" noWrap>
          {row.verified_by}
        </Typography>
        <Typography variant="caption" color="text.secondary" noWrap>
          {getDayPersian(parseServerTime(row.verified_at)?.format('YYYY-MM-DD HH:mm'))}
        </Typography>
      </Stack>
    )}
  </Stack>
);

const columns = [
  {
    headerName: 'User',
    field: 'user.full_name',
    width: 160,
    renderCell: 'complexField'
  },
  {
    headerName: 'Total',
    field: 'total',
    width: 140,
    renderCell: 'price'
  },
  {
    headerName: 'Order',
    field: 'order',
    width: 150,
    renderCell: 'linkedOrder'
  },
  {
    headerName: 'Bank',
    field: 'payment_account.bank_name',
    width: 110,
    renderCell: 'complexField'
  },
  {
    headerName: 'Card',
    field: 'payment_account.card_number',
    width: 150,
    renderCell: 'complexField'
  },
  {
    headerName: 'Method',
    field: 'method',
    width: 90,
    renderCell: 'typeIcon'
  },
  {
    headerName: 'Status',
    field: 'status',
    width: 140,
    renderCell: 'orderStatus'
  },
  {
    headerName: 'Verify',
    field: 'verify',
    width: 160,
    renderCell: renderVerify
  },
  {
    headerName: 'Paid',
    field: 'paid_at',
    renderCell: 'date',
    width: 120
  },
  {
    headerName: 'Modified',
    field: 'modified_at',
    renderCell: 'date',
    width: 120
  }
];

export default columns;
