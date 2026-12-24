import { Box, Typography } from '@mui/material';

/** Page title with its main actions; on a phone both share one row when they fit. */
const PageHeader = ({ title, children }) => (
  <Box
    display="flex"
    flexWrap="wrap"
    alignItems="center"
    justifyContent="space-between"
    gap={1}
    mb={2}
  >
    <Typography variant="h4" component="h1">
      {title}
    </Typography>
    {children && (
      <Box display="flex" flexWrap="wrap" alignItems="center" gap={1}>
        {children}
      </Box>
    )}
  </Box>
);

export default PageHeader;
