import GLOBAL, { enumLabel } from 'components/variables';
import { tokens } from 'theme/tokens';
import Chip from '.';

/** The logo's yellow dot: something waits for the admin. */
export const AttentionDot = () => (
  <span
    aria-hidden
    style={{
      display: 'inline-block',
      flexShrink: 0,
      width: 8,
      height: 8,
      borderRadius: '50%',
      background: tokens.attention
    }}
  />
);

const Status = ({ value, ...props }) => (
  <Chip
    size="small"
    color={GLOBAL.statusColors[value] || 'secondary'}
    icon={value === 'PENDING' ? <AttentionDot /> : undefined}
    label={enumLabel(value)}
    sx={{ m: 0 }}
    {...props}
  />
);

export default Status;
