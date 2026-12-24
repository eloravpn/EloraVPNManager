import { Box, Button, Typography } from '@mui/material';
import { lazy, Suspense } from 'react';

// The help code did not download. React.lazy remembers that, so only a reload can recover.
const HelpLoadFailed = () => (
  <Box role="alert" p={2}>
    <Typography mb={2}>
      راهنما بارگذاری نشد
      <br />
      Help could not be loaded
    </Typography>
    <Button variant="contained" onClick={() => window.location.reload()}>
      تلاش دوباره / Retry
    </Button>
  </Box>
);

// on demand: the Markdown library is only needed here
const HelpPage = lazy(() => import('.').catch(() => ({ default: HelpLoadFailed })));

const LazyHelp = ({ audience }) => (
  <Suspense fallback={null}>
    <HelpPage audience={audience} />
  </Suspense>
);

export default LazyHelp;
