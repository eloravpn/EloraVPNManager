import { NotInterested, TaskAlt } from '@mui/icons-material';
import { Stack, Typography } from '@mui/material';
import Status from 'components/chip/Status';
import { TwoLines } from 'components/grid_data/cells';
import { enumLabel } from 'components/variables';
import { separateNum } from 'utils';
import { showMoment } from 'utils/moments';

/**
 * A bot top-up starts with verify on, before anybody has looked at it, and keeps it when it is
 * rejected. Without a name only a paid one was approved by somebody.
 */
export const isConfirmed = (row) =>
  Boolean(row.verify && (row.verified_by || row.status === 'PAID'));

export const verifyState = (row) => {
  if (!row.verify) return { main: 'Unverified' };
  if (row.reviewed_by && row.reversed) {
    return { main: `Approved by ${row.reviewed_by}`, sub: 'Reversed' };
  }
  if (row.reviewed_by && row.status !== 'PENDING') {
    const verb = row.status === 'PAID' ? 'Approved' : 'Rejected';
    return { main: `${verb} by ${row.reviewed_by}` };
  }
  if (row.verified_by) return { main: row.verified_by, sub: showMoment(row.verified_at) };
  return isConfirmed(row) ? { main: 'Verified', sub: 'No name saved' } : { main: 'Not confirmed' };
};

const renderVerify = ({ row }) => {
  const confirmed = isConfirmed(row);
  return (
    <Stack direction="row" alignItems="center" spacing={0.5} minWidth={0}>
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

// The table has to fit a 1280px screen beside the open menu, so the method shares a cell.
const renderStatus = ({ row }) => (
  <Stack alignItems="flex-start" minWidth={0}>
    <Status value={row.status} />
    <Typography variant="caption" color="text.secondary" noWrap>
      {enumLabel(row.method)}
    </Typography>
  </Stack>
);

const columns = [
  {
    headerName: 'User',
    field: 'user.full_name',
    minWidth: 100,
    flex: 1.2,
    renderCell: 'complexField'
  },
  {
    headerName: 'Amount (Toman)',
    field: 'total',
    minWidth: 116,
    renderCell: renderAmount,
    align: 'right',
    headerAlign: 'right'
  },
  {
    headerName: 'Order',
    field: 'order',
    minWidth: 106,
    renderCell: 'linkedOrder'
  },
  {
    headerName: 'Bank account',
    field: 'payment_account',
    minWidth: 136,
    sortable: false,
    renderCell: ({ row: { payment_account: account } }) =>
      account ? <TwoLines main={account.bank_name} sub={account.card_number} /> : '—'
  },
  {
    headerName: 'Status',
    description: 'Status, then the payment method',
    field: 'status',
    minWidth: 114,
    renderCell: renderStatus
  },
  {
    headerName: 'Verified by',
    field: 'verify',
    minWidth: 136,
    renderCell: renderVerify
  },
  {
    headerName: 'Paid',
    field: 'paid_at',
    minWidth: 168,
    renderCell: ({ row }) => (
      <TwoLines main={showMoment(row.paid_at)} sub={`Modified ${showMoment(row.modified_at)}`} />
    )
  }
];

export default columns;
