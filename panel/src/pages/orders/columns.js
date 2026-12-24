const columns = [
  {
    headerName: 'User',
    field: 'user.full_name',
    renderCell: 'complexField',
    minWidth: 120,
    flex: 1.3
  },
  {
    headerName: 'Account',
    field: 'account.email',
    renderCell: 'complexField',
    minWidth: 90
  },
  {
    headerName: 'Service',
    field: 'service.name',
    renderCell: 'complexField',
    minWidth: 120,
    flex: 1.2
  },
  {
    headerName: 'Final price',
    field: 'total',
    renderCell: 'total',
    minWidth: 128
  },
  {
    headerName: 'Paid',
    field: 'paid_amount',
    renderCell: 'price',
    minWidth: 128
  },
  {
    headerName: 'Status',
    field: 'status',
    renderCell: 'orderStatus',
    minWidth: 115
  },
  {
    headerName: 'Created',
    field: 'created_at',
    renderCell: 'date',
    minWidth: 140
  },
  {
    headerName: 'Modified',
    field: 'modified_at',
    renderCell: 'date',
    minWidth: 140
  }
];

export default columns;
