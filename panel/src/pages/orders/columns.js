const columns = [
  {
    headerName: 'User',
    field: 'user.full_name',
    renderCell: 'complexField',
    width: 100
  },
  {
    headerName: 'Account Email',
    field: 'account.email',
    renderCell: 'complexField',
    width: 80
  },
  {
    headerName: 'Service',
    field: 'service.name',
    renderCell: 'complexField',
    width: 120
  },
  {
    headerName: 'Final price',
    field: 'total',
    renderCell: 'total',
    width: 120
  },
  {
    headerName: 'Paid',
    field: 'paid_amount',
    renderCell: 'price',
    width: 120
  },
  {
    headerName: 'Status',
    field: 'status',
    renderCell: 'orderStatus',
    width: 130
  },
  {
    headerName: 'Created',
    field: 'created_at',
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
