const columns = [
  {
    headerName: 'Owner',
    field: 'owner_family',
    minWidth: 100
  },
  {
    headerName: 'Card Number',
    field: 'card_number',
    minWidth: 150
  },
  {
    headerName: 'Account Number',
    field: 'account_number',
    minWidth: 150
  },
  {
    headerName: 'Status',
    field: 'enable',
    width: 80,
    renderCell: 'status'
  },
  {
    headerName: 'Modified',
    field: 'modified_at',
    renderCell: 'date',
    minWidth: 130
  }
];

export default columns;
