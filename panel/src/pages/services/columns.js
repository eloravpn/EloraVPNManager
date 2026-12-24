const columns = [
  {
    headerName: 'Name',
    field: 'name',
    minWidth: 160,
    flex: 1.5
  },
  {
    headerName: 'Duration',
    field: 'duration',
    width: 80
  },

  {
    headerName: 'Zones',
    field: 'host_zones',
    renderCell: 'array',
    minWidth: 180,
    flex: 2
  },
  {
    headerName: 'Price (Toman)',
    field: 'price',
    renderCell: 'price',
    minWidth: 120,
    align: 'right',
    headerAlign: 'right'
  },
  {
    headerName: 'Data (GB)',
    field: 'data_limit',
    renderCell: 'datalimit',
    minWidth: 95
  },
  {
    headerName: 'Enabled',
    field: 'enable',
    renderCell: 'status',
    width: 80
  },
  {
    headerName: 'Modified',
    field: 'modified_at',
    renderCell: 'date',
    minWidth: 140
  }
];

export default columns;
