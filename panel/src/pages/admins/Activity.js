import { Typography } from '@mui/material';
import CustomGrid from 'components/grid_data';
import api from 'components/httpService/api';
import { activityText } from './activityText';

// The table has two lines for a sentence; a phone card shows all of it.
const Sentence = ({ row }) => {
  const text = activityText(row);
  return (
    <Typography
      component="span"
      variant="inherit"
      title={text}
      dir="auto"
      sx={{
        whiteSpace: 'normal',
        overflowWrap: 'anywhere',
        overflow: 'hidden',
        lineHeight: 1.4,
        display: '-webkit-box',
        WebkitBoxOrient: 'vertical',
        WebkitLineClamp: { xs: 'none', sm: '2' }
      }}
    >
      {text}
    </Typography>
  );
};

const columns = [
  { headerName: 'When', field: 'created_at', width: 150, sortable: false, renderCell: 'date' },
  { headerName: 'What', field: 'action', minWidth: 300, sortable: false, renderCell: Sentence },
  {
    headerName: 'IP address',
    field: 'ip',
    width: 140,
    sortable: false,
    renderCell: ({ row }) => row.ip || '—'
  }
];

const Activity = () => (
  <CustomGrid
    name="activity"
    url={`${api.admins}/activity`}
    columns={columns}
    paginateServ
    noSearch
    sortItem={[]}
    defaultSort={{ value: 'created', ASC: false }}
  />
);

export default Activity;
