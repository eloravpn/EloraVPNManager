const columns = [
  {
    headerName: 'Name',
    field: 'name'
  },
  {
    headerName: 'Domain',
    field: 'domain'
  },

  {
    headerName: 'IP',
    field: 'ip'
  },
  {
    headerName: 'Master',
    field: 'master',
    renderCell: 'status'
  },

  {
    headerName: 'Enabled',
    field: 'enable',
    renderCell: 'status'
  },
  {
    headerName: 'Modified',
    field: 'modified_at',
    renderCell: 'date'
  }
];

export default columns;
