const columns = [
  {
    headerName: 'Message',
    field: 'message',
    renderCell: 'message',
    minWidth: 220,
    flex: 3
  },
  {
    headerName: 'Status',
    field: 'status',
    renderCell: 'orderStatus',
    minWidth: 100
  },
  {
    headerName: 'Approved',
    field: 'approve',
    renderCell: 'status',
    width: 100
  },
  {
    headerName: 'Type',
    field: 'type',
    renderCell: 'label',
    minWidth: 110
  },
  {
    headerName: 'Details',
    field: 'details',
    minWidth: 120
  },
  {
    headerName: 'Modified',
    field: 'modified_at',
    renderCell: 'date',
    minWidth: 145
  }
];

export default columns;
