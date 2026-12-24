const columns = [
  {
    headerName: 'Customer',
    field: 'full_name',
    width: 120
  },
  {
    headerName: 'Service',
    field: 'service_title',
    width: 150
  },
  {
    headerName: 'Usage',
    field: JSON.stringify(['used_traffic', 'used_traffic_percent', 'data_limit']),
    renderCell: 'progress',
    width: 230
  },
  {
    headerName: 'Time left',
    field: 'expired_at',
    renderCell: 'progressDay',
    width: 150
  },
  {
    headerName: 'Status',
    field: 'enable',
    renderCell: 'status',
    width: 90
  },
  {
    headerName: 'Modified',
    field: 'modified_at',
    renderCell: 'date',
    minWidth: 136
  }
];

export default columns;
