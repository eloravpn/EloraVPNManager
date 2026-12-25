import Chip from 'components/chip';
import { enumLabel } from 'components/variables';
import { showMoment } from 'utils/moments';

/** One word for an admin: what stops them from working comes first. */
export const statusOf = ({ enable, must_change_password }) => {
  if (!enable) return { label: 'Disabled', color: 'secondary' };
  if (must_change_password) return { label: 'Must change password', color: 'warning' };
  return { label: 'Active', color: 'success' };
};

const columns = [
  {
    headerName: 'Name',
    field: 'full_name',
    minWidth: 130,
    renderCell: ({ row }) => <bdi>{row.full_name || row.username}</bdi>
  },
  { headerName: 'Username', field: 'username', minWidth: 110, renderCell: 'complexField' },
  {
    headerName: 'Role',
    field: 'role',
    minWidth: 80,
    renderCell: ({ row }) => enumLabel(row.role)
  },
  {
    headerName: 'Telegram',
    field: 'telegram_id',
    minWidth: 120,
    renderCell: ({ row }) => {
      if (!row.telegram_id) return 'Not linked';
      return row.telegram_username ? `@${row.telegram_username}` : String(row.telegram_id);
    }
  },
  {
    headerName: 'Last sign-in',
    field: 'last_login_at',
    minWidth: 140,
    renderCell: ({ row }) => (row.last_login_at ? showMoment(row.last_login_at) : 'Never')
  },
  {
    headerName: 'Status',
    field: 'enable',
    minWidth: 180,
    renderCell: ({ row }) => <Chip size="small" sx={{ m: 0 }} {...statusOf(row)} />
  }
].map((column) => ({ sortable: false, ...column }));

export default columns;
