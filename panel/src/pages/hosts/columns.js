import { hostContact, StateCell } from 'pages/inbounds/state';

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
    headerName: 'Last contact',
    field: 'last_contact_at',
    renderCell: ({ row }) => <StateCell {...hostContact(row)} />,
    flex: 1.5,
    minWidth: 240
  },
  {
    headerName: 'Modified',
    field: 'modified_at',
    renderCell: 'date'
  }
];

export default columns;
