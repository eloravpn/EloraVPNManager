// Users list columns. Aggregates (accounts, invited, bonus, paid, spent) come
// from GET /users/?with_stats=true; see EloraVPNManager src/users/service.py.
const columns = [
  {
    headerName: 'Full Name',
    field: 'full_name',
    minWidth: 140,
    flex: 1
  },
  {
    headerName: 'Contact',
    field: JSON.stringify([
      { name: 'username', headerName: 'Username', color: 'success' },
      { name: 'telegram_username', headerName: 'Telegram Username', color: 'primary' },
      { name: 'telegram_chat_id', headerName: 'Telegram Chat ID', color: 'secondary' }
    ]),
    renderCell: 'multiBadge',
    width: 230,
    sortable: false
  },
  {
    headerName: 'Balance',
    field: 'balance',
    renderCell: 'balance',
    width: 120,
    align: 'right',
    headerAlign: 'right'
  },
  {
    headerName: 'Accounts',
    description: 'Active / total VPN accounts',
    field: 'total_accounts',
    renderCell: 'accounts',
    width: 95,
    sortable: false
  },
  {
    headerName: 'Invited',
    description: 'Friends who joined with this user as referrer',
    field: 'invited_count',
    renderCell: 'amount',
    width: 80,
    align: 'right',
    headerAlign: 'right',
    sortable: false
  },
  {
    headerName: 'Bonus',
    description: 'Total bonus credited (top-up bonuses and manual BONUS transactions)',
    field: 'bonus_total',
    renderCell: 'amount',
    width: 110,
    align: 'right',
    headerAlign: 'right',
    sortable: false
  },
  {
    headerName: 'Paid',
    description: 'Sum of PAID payments',
    field: 'total_paid',
    renderCell: 'amount',
    width: 120,
    align: 'right',
    headerAlign: 'right',
    sortable: false,
    hideOnMobile: true
  },
  {
    headerName: 'Spent',
    description: 'Net order total (after discount), canceled orders excluded',
    field: 'total_spent',
    renderCell: 'amount',
    width: 120,
    align: 'right',
    headerAlign: 'right',
    sortable: false
  },
  {
    headerName: 'Enable',
    field: 'enable',
    renderCell: 'status',
    width: 70,
    sortable: false,
    hideOnMobile: true
  },
  {
    headerName: 'Joined',
    field: 'created_at',
    renderCell: 'date',
    width: 135,
    sortable: false
  }
];

export default columns;
