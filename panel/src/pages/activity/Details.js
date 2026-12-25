import CloseIcon from '@mui/icons-material/Close';
import {
  Box,
  Drawer,
  IconButton,
  Link,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography
} from '@mui/material';
import { enumLabel } from 'components/variables';
import { Link as RouterLink } from 'react-router-dom';
import { separateNum } from 'utils';
import { showMoment } from 'utils/moments';
import { RESULTS, actorText, showValue } from './activityFormat';

const Lines = ({ label, rows }) => (
  <Table size="small" aria-label={label} sx={{ mt: 2 }}>
    <TableBody>
      {rows.map(([name, value]) => (
        <TableRow key={name}>
          <TableCell component="th" scope="row" sx={{ width: 140, color: 'text.secondary' }}>
            {name}
          </TableCell>
          <TableCell sx={{ overflowWrap: 'anywhere' }}>
            <bdi>{value}</bdi>
          </TableCell>
        </TableRow>
      ))}
    </TableBody>
  </Table>
);

const Content = ({ row, label }) => {
  const { changed, also_changed: alsoChanged, ...others } = row.details || {};
  const customer = row.user_name || (row.user_id && `Customer #${row.user_id}`);
  const fields = [
    ['Time', showMoment(row.created_at)],
    ['Result', RESULTS[row.result]?.name || row.result],
    ['By', actorText(row)],
    [
      'Customer',
      row.user_id ? (
        <Link component={RouterLink} to={`/users/${row.user_id}/statement`}>
          {customer}
        </Link>
      ) : (
        customer
      )
    ],
    ['Telegram ID', row.telegram_id],
    [
      'Order',
      row.order_id && (
        <Link component={RouterLink} to={`/orders/${row.order_id}`}>
          #{row.order_id}
        </Link>
      )
    ],
    ['Payment', row.payment_id && `#${row.payment_id}`],
    ['Account', row.account_id && `#${row.account_id}`],
    ['Balance change', row.amount !== null && `${separateNum(row.amount, ',', '')} Toman`],
    ['Entry', `#${row.id}, ${row.action}`]
  ].filter(([, value]) => value);

  return (
    <>
      <Typography dir="auto" sx={{ overflowWrap: 'anywhere' }}>
        {row.summary}
      </Typography>
      <Lines label={label} rows={fields} />
      {changed && (
        <Table size="small" aria-label="Changes" sx={{ mt: 2 }}>
          <TableHead>
            <TableRow>
              <TableCell>Changed</TableCell>
              <TableCell>Before</TableCell>
              <TableCell>After</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {Object.entries(changed).map(([name, values]) => (
              <TableRow key={name}>
                <TableCell component="th" scope="row">
                  {enumLabel(name)}
                </TableCell>
                {[0, 1].map((side) => (
                  <TableCell key={side} sx={{ overflowWrap: 'anywhere' }}>
                    <bdi>{showValue(name, values[side])}</bdi>
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      {alsoChanged && (
        <Typography variant="body2" sx={{ mt: 2 }}>
          Also changed, values not kept: <span>{alsoChanged.map(enumLabel).join(', ')}</span>
        </Typography>
      )}
      {Object.keys(others).length > 0 && (
        <Lines
          label="More"
          rows={Object.entries(others).map(([name, value]) => [
            enumLabel(name),
            showValue(name, value)
          ])}
        />
      )}
    </>
  );
};

const Details = ({ row, label, open, onClose }) => (
  <Drawer
    anchor="right"
    open={open}
    onClose={onClose}
    PaperProps={{ role: 'dialog', 'aria-modal': true, 'aria-labelledby': 'activity-details' }}
  >
    <Box sx={{ width: { xs: '100vw', sm: 480 }, p: 2 }}>
      <Box display="flex" alignItems="center" justifyContent="space-between" mb={1}>
        <Typography id="activity-details" variant="h6" component="h2">
          {label}
        </Typography>
        <IconButton aria-label="Close details" edge="end" onClick={onClose}>
          <CloseIcon />
        </IconButton>
      </Box>
      {row && <Content row={row} label={label} />}
    </Box>
  </Drawer>
);

export default Details;
