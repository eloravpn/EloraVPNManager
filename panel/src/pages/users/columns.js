// Users list columns. Aggregates (accounts, invited, bonus, paid, spent, referrer_name)
// come from GET /users/?with_stats=true; see EloraVPNManager src/users/service.py.
// Money cells carry no unit; the header tooltip names it, so the columns stay narrow.
const money = { renderCell: 'amount', minWidth: 92, align: 'right', headerAlign: 'right' };

const columns = [
  {
    headerName: 'User',
    description: 'Name, then Telegram username or chat ID',
    field: 'full_name',
    renderCell: 'user',
    minWidth: 170,
    flex: 1.6
  },
  {
    headerName: 'Referred by',
    field: 'referral_user_id',
    renderCell: 'referrer',
    minWidth: 120,
    sortable: false
  },
  {
    headerName: 'Balance',
    description: 'Wallet balance in Toman; red means the user owes',
    field: 'balance',
    renderCell: 'balance',
    minWidth: 100,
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
    headerName: 'Invited',
    description: 'Friends who joined with this user as referrer',
    field: 'invited_count',
    renderCell: 'amount',
    minWidth: 70,
    flex: 0.5,
    align: 'right',
    headerAlign: 'right',
    sortable: false
  },
  {
    ...money,
    headerName: 'Bonus',
    description: 'Total bonus credited in Toman (top-up bonuses and manual BONUS transactions)',
    field: 'bonus_total',
    sortable: false
  },
  {
    ...money,
    headerName: 'Paid',
    description: 'Sum of PAID payments in Toman',
    field: 'total_paid',
    sortable: false,
    hideOnMobile: true
  },
  {
    ...money,
    headerName: 'Spent',
    description: 'Net order total in Toman (after discount), canceled orders excluded',
    field: 'total_spent',
    sortable: false
  },
  {
    headerName: 'Enable',
    field: 'enable',
    renderCell: 'status',
    width: 72,
    align: 'center',
    headerAlign: 'center',
    sortable: false,
    hideOnMobile: true
  },
  {
    headerName: 'Joined',
    field: 'created_at',
    renderCell: 'date',
    width: 128,
    sortable: false
  }
];

export default columns;
