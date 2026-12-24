import { TwoLines } from 'components/grid_data/cells';
import { getDayPersian } from 'utils';

const columns = [
  {
    headerName: 'User',
    field: 'user.full_name',
    renderCell: 'complexField',
    minWidth: 110,
    flex: 1.3
  },
  {
    headerName: 'Account',
    field: 'account.email',
    renderCell: 'complexField',
    minWidth: 136
  },
  {
    headerName: 'Service',
    field: 'service.name',
    renderCell: 'complexField',
    minWidth: 116,
    flex: 1.2
  },
  {
    headerName: 'Final price (Toman)',
    field: 'total',
    renderCell: 'total',
    minWidth: 136,
    align: 'right',
    headerAlign: 'right'
  },
  {
    headerName: 'Paid (Toman)',
    field: 'paid_amount',
    renderCell: 'price',
    minWidth: 104,
    align: 'right',
    headerAlign: 'right'
  },
  {
    headerName: 'Status',
    field: 'status',
    renderCell: 'orderStatus',
    minWidth: 107
  },
  {
    headerName: 'Created',
    field: 'created_at',
    minWidth: 168,
    renderCell: ({ row }) => (
      <TwoLines
        main={getDayPersian(row.created_at)}
        sub={`Modified ${getDayPersian(row.modified_at)}`}
      />
    )
  }
];

export default columns;
