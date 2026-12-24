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
    width: 100
  },

  {
    headerName: 'Zones',
    field: 'host_zones',
    renderCell: 'array',
    minWidth: 180,
    flex: 2
  },
  {
    headerName: 'Price',
    field: 'price',
    renderCell: 'price'
  },
  {
    headerName: 'Data (GB)',
    field: 'data_limit',
    renderCell: 'datalimit'
  },
  {
    headerName: 'Enabled',
    field: 'enable',
    renderCell: 'status',
    width: 100
  },
  {
    headerName: 'Modified',
    field: 'modified_at',
    renderCell: 'date',
    minWidth: 145
  }
];

export default columns;
