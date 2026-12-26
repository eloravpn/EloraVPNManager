import { Link, Stack, Typography } from '@mui/material';
import { Link as RouterLink } from 'react-router-dom';
import Chip from 'components/chip';
import Progress from 'components/progress';
import { separateNum } from 'utils';
import { showMoment } from 'utils/moments';
import { segmentLabel } from './campaignFormat';

const STATUS = {
  sending: { label: 'Sending', color: 'info' },
  completed: { label: 'Completed', color: 'success' },
  canceled: { label: 'Canceled', color: 'default' }
};

// Cell renderers are functions: the grids call them with the row params.
const renderName = ({ row }) => (
  <Stack minWidth={0}>
    <Typography variant="body2" fontWeight={500} noWrap>
      {row.name}
    </Typography>
    <Typography variant="caption" color="text.secondary" noWrap>
      {segmentLabel(row.segment, row.segment_days)}
    </Typography>
  </Stack>
);

const renderCreated = ({ row }) => (
  <Typography variant="body2" component={'span'}>
    {showMoment(row.created_at)}
  </Typography>
);

const renderProgress = ({ row }) => {
  const sent = row.counts?.sent ?? 0;
  const failed = row.counts?.failed ?? 0;
  const total = row.total_recipients || 0;
  const percent = total ? Math.round((sent / total) * 100) : 0;
  return (
    <Stack minWidth={0}>
      <Progress
        value={percent}
        color="primary"
        secondaryLabel={`${separateNum(sent, ',', '')} / ${separateNum(total, ',', '')}`}
      />
      {failed > 0 && (
        <Link
          component={RouterLink}
          to={`/notifications?campaign_id=${row.id}`}
          underline="hover"
          onClick={(e) => e.stopPropagation()}
          sx={{ color: 'error.main', typography: 'caption' }}
        >
          {`${separateNum(failed, ',', '')} failed`}
        </Link>
      )}
    </Stack>
  );
};

const renderStatus = ({ row }) => {
  const status = STATUS[row.status] ?? { label: row.status, color: 'default' };
  return <Chip label={status.label} color={status.color} size="small" />;
};

export const campaignColumns = [
  { headerName: 'Campaign', field: 'name', flex: 2, renderCell: renderName },
  { headerName: 'Created', field: 'created_at', width: 150, renderCell: renderCreated },
  { headerName: 'Progress', field: 'counts', flex: 2, renderCell: renderProgress },
  { headerName: 'Status', field: 'status', width: 130, renderCell: renderStatus }
];
