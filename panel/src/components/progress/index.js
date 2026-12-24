import { Box, LinearProgress, Typography } from '@mui/material';

const Progress = ({ value, secondaryLabel, color }) => (
  <Box sx={{ width: '100%', minWidth: 0 }}>
    <Typography variant="body2" noWrap title={secondaryLabel}>
      {secondaryLabel}
    </Typography>
    <LinearProgress
      variant="determinate"
      aria-label={secondaryLabel}
      value={Math.min(100, Math.max(0, value || 0))}
      color={color || (value >= 70 && 'error') || (value >= 50 && 'danger') || 'success'}
      sx={{ height: 6, borderRadius: 3 }}
    />
  </Box>
);

export default Progress;
