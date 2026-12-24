const columns = [
  {
    headerName: 'User',
    field: 'user.full_name',
    renderCell: 'complexField'
  },
  {
    headerName: 'Type',
    field: 'type',
    width: 150,
    renderCell: 'typeIcon'
  },
  {
    headerName: 'Amount (Toman)',
    field: 'amount',
    renderCell: 'transactionStatus',
    minWidth: 150,
    align: 'right',
    headerAlign: 'right'
  },
  {
    headerName: 'Order',
    field: 'order',
    renderCell: 'linkedOrder'
  },
  {
    headerName: 'Created',
    field: 'created_at',
    renderCell: 'date'
  }
];

export default columns;
