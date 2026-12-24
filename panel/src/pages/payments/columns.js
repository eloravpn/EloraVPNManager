import { NotInterested, TaskAlt } from '@mui/icons-material';
import { Stack } from '@mui/material';
import { TwoLines } from 'components/grid_data/cells';
import { getDayPersian, separateNum } from 'utils';

/**
 * A bot top-up starts with verify on, before anybody has looked at it, and keeps it when it is
 * rejected. Without a name only a paid one was approved by somebody.
 */
export const isConfirmed = (row) =>
  Boolean(row.verify && (row.verified_by || row.status === 'PAID'));

export const verifyState = (row) => {
  if (!row.verify) return { main: 'Unverified' };
  if (row.verified_by) return { main: row.verified_by, sub: getDayPersian(row.verified_at) };
  return isConfirmed(row) ? { main: 'Verified', sub: 'No name saved' } : { main: 'Not confirmed' };
};

const renderVerify = ({ row }) => {
  const confirmed = isConfirmed(row);
  return (
    <Stack direction="row" alignItems="center" spacing={1} minWidth={0}>
      {confirmed ? (
        <TaskAlt fontSize="small" color="success" titleAccess="Verified" />
      ) : (
        <NotInterested fontSize="small" color="secondary" titleAccess="Not verified" />
      )}
      <TwoLines {...verifyState(row)} />
    </Stack>
  );
};

// `total` of a bot top-up is 0 until an admin approves it; the customer's own number is shown.
export const waitsForApproval = (row) =>
  row.status === 'PENDING' && !row.total && row.submitted_amount > 0;

const renderAmount = ({ row }) =>
  waitsForApproval(row) ? (
    <TwoLines main={separateNum(row.submitted_amount, ',', '')} sub="Submitted" />
  ) : (
    separateNum(row.total, ',', '')
  );

const columns = [
  {
    headerName: 'User',
    field: 'user.full_name',
    minWidth: 105,
    flex: 1.2,
    renderCell: 'complexField'
  },
  {
    headerName: 'Amount (Toman)',
    field: 'total',
    minWidth: 120,
    renderCell: renderAmount,
    align: 'right',
    headerAlign: 'right'
  },
  {
    headerName: 'Order',
    field: 'order',
    minWidth: 110,
    renderCell: 'linkedOrder'
  },
  {
    headerName: 'Bank account',
    field: 'payment_account',
    minWidth: 140,
    sortable: false,
    renderCell: ({ row: { payment_account: account } }) =>
      account ? <TwoLines main={account.bank_name} sub={account.card_number} /> : '—'
  },
  {
    headerName: 'Method',
    field: 'method',
    minWidth: 125,
    renderCell: 'typeIcon'
  },
  {
    headerName: 'Status',
    field: 'status',
    minWidth: 105,
    renderCell: 'orderStatus'
  },
  {
    headerName: 'Verified by',
    field: 'verify',
    minWidth: 145,
    renderCell: renderVerify
  },
  {
    headerName: 'Paid',
    field: 'paid_at',
    minWidth: 170,
    renderCell: ({ row }) => (
      <TwoLines
        main={getDayPersian(row.paid_at)}
        sub={`Modified ${getDayPersian(row.modified_at)}`}
      />
    )
  }
];

export default columns;
