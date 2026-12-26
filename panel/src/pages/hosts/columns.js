import { hostAccounts, hostContact, StateCell } from 'pages/inbounds/state';

const columns = [
  {
    headerName: 'Name',
    field: 'name'
  },
  {
    headerName: 'Panel address',
    field: 'domain'
  },

  {
    headerName: 'IP',
    field: 'ip'
  },
  {
    headerName: 'HTTPS',
    field: 'master',
    renderCell: 'status'
  },

  {
    headerName: 'Accounts',
    field: 'enable',
    renderCell: ({ row }) => <StateCell {...hostAccounts(row)} wrap />,
    minWidth: 170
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
