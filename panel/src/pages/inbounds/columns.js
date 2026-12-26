import { Stack } from '@mui/material';
import Chip from 'components/chip';
import { accountsState, inboundState, linkState, StateCell } from './state';

const shownLinks = (row) => {
  const shown = row.links.filter((link) => linkState(link, row).text === 'Shown').length;
  const total = row.links.length;
  return shown === total ? total : `${shown} of ${total} shown`;
};

const columns = [
  {
    headerName: 'Name',
    field: 'remark',
    renderCell: 'complexField',
    minWidth: 120
  },
  {
    headerName: 'Host',
    field: 'host.name',
    renderCell: 'complexField',
    sortable: false,
    minWidth: 100
  },
  {
    headerName: 'Type',
    field: 'protocol',
    minWidth: 210,
    renderCell: ({ row }) => (
      <Stack direction="row" gap={0.5} flexWrap={{ xs: 'wrap', sm: 'nowrap' }}>
        {[row.protocol, row.network, row.security].filter(Boolean).map((label, idx) => (
          <Chip key={idx} size="small" color="secondary" label={label} sx={{ m: 0 }} />
        ))}
      </Stack>
    )
  },
  {
    headerName: 'Port',
    field: 'port',
    renderCell: ({ row }) => row.port ?? '—',
    width: 70
  },
  {
    headerName: 'Accounts',
    field: 'enable',
    renderCell: ({ row }) => <StateCell {...accountsState(row)} wrap />,
    minWidth: 170
  },
  {
    headerName: 'x-ui state',
    field: 'x_ui_state',
    renderCell: ({ row }) => <StateCell {...inboundState(row)} />,
    flex: 1.5,
    minWidth: 150
  },
  {
    headerName: 'Links',
    field: 'links',
    renderCell: ({ row }) => shownLinks(row),
    sortable: false,
    width: 110
  },
  {
    headerName: 'Modified',
    field: 'modified_at',
    renderCell: 'date',
    minWidth: 136
  }
];

export default columns;
