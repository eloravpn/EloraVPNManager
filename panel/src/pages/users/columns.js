import { renderCell, TwoLines } from 'components/grid_data/cells';
import { separateNum } from 'utils';

// Users list columns. Aggregates (accounts, invited, bonus, paid, spent, referrer_name)
// come from GET /users/?with_stats=true; see EloraVPNManager src/users/service.py.
// Money cells carry no unit; the header tooltip names it, so the columns stay narrow.
const money = { minWidth: 100, align: 'right', headerAlign: 'right' };

const count = (value) => separateNum(Number(value) || 0, ',', '');

const columns = [
  {
    headerName: 'User',
    description: 'Name, then Telegram username or chat ID',
    field: 'full_name',
    renderCell: 'user',
    minWidth: 140,
    flex: 1.6
  },
  {
    headerName: 'Referred by',
    field: 'referral_user_id',
    renderCell: 'referrer',
    minWidth: 108,
    sortable: false
  },
  {
    headerName: 'Balance',
    description: 'Wallet balance in Toman; red means the user owes',
    field: 'balance',
    renderCell: 'balance',
    minWidth: 110,
    align: 'right',
    headerAlign: 'right'
  },
  {
    headerName: 'Accounts',
    description: 'Active / total VPN accounts',
    field: 'total_accounts',
    renderCell: 'accounts',
    minWidth: 84,
    flex: 0.6,
    sortable: false
  },
  {
    ...money,
    headerName: 'Bonus',
    description:
      'Total bonus in Toman (top-up and manual bonuses), without reversed ones; then the friends who joined with this user as referrer',
    field: 'bonus_total',
    renderCell: ({ row }) => (
      <TwoLines
        main={renderCell('amount', row, 'bonus_total')}
        sub={`${count(row.invited_count)} invited`}
      />
    ),
    sortable: false
  },
  {
    ...money,
    headerName: 'Spent',
    description:
      'Paid and completed orders in Toman, after discounts and refunds; then the sum of PAID payments',
    field: 'total_spent',
    minWidth: 130,
    renderCell: ({ row }) => (
      <TwoLines
        main={renderCell('amount', row, 'total_spent')}
        sub={`Paid ${count(row.total_paid)}`}
      />
    ),
    sortable: false
  },
  {
    headerName: 'Enabled',
    field: 'enable',
    renderCell: 'status',
    width: 70,
    align: 'center',
    headerAlign: 'center',
    sortable: false,
    hideOnMobile: true
  },
  {
    headerName: 'Joined',
    field: 'created_at',
    renderCell: 'date',
    width: 136,
    sortable: false
  }
];

export default columns;
