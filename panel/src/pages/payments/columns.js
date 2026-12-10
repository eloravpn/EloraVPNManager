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
    width: 90,
    renderCell: 'orderStatus'
  },
  {
    headerName: 'Verify',
    field: 'verify',
    width: 80,
    renderCell: 'status'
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
