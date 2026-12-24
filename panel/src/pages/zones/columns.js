const columns = [
  {
    headerName: 'Name',
    field: 'name',
    width: 200
  },

  {
    headerName: 'Max Account',
    field: 'max_account',
    width: 100
  },
  {
    headerName: 'Enabled',
    field: 'enable',
    renderCell: 'status',
    width: 100
  },
  {
    headerName: 'Description',
    field: 'description'
  },
  {
    headerName: 'Modified',
    field: 'modified_at',
    renderCell: 'date'
  }
];

export default columns;
