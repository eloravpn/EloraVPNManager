import {
  Alert,
  Card,
  Grid,
  Link,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableRow,
  Typography
} from '@mui/material';
import Button from 'components/button';
import { useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { formatPaymentAccountLabel } from 'pages/payments/add_edit/discountUtils';
import { separateNum } from 'utils';
import { today } from 'utils/tehranDays';
import PeriodView from './PeriodView';

const money = (value) => separateNum(value, ',', '');

const Lines = ({ title, rows }) => (
  <Card sx={{ mb: 2 }}>
    <Typography variant="h6" component="h2" sx={{ p: 2, pb: 0 }}>
      {title}
    </Typography>
    <TableContainer>
      <Table size="small" aria-label={title}>
        <TableBody>
          {rows.map(([label, value, kind]) => (
            <TableRow key={label}>
              <TableCell
                component="th"
                scope="row"
                sx={{ pl: kind === 'part' ? 5 : 2, fontWeight: kind === 'total' ? 700 : 400 }}
              >
                {label}
              </TableCell>
              <TableCell
                align="right"
                sx={{
                  fontWeight: kind === 'total' ? 700 : 400,
                  fontVariantNumeric: 'tabular-nums',
                  color: value < 0 ? 'error.main' : undefined
                }}
              >
                {money(value)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  </Card>
);

const accountLabel = (row) =>
  row.payment_account_id
    ? `#${row.payment_account_id} ${formatPaymentAccountLabel(row)}`.trim()
    : 'No bank account';

const SHOWN_DIFFERENCES = 5;

const MoneyReport = () => {
  const [showAll, setShowAll] = useState(false);
  const [initial] = useState(() => ({
    start_date: today().subtract(29, 'day'),
    end_date: today()
  }));

  return (
    <>
      <Typography variant="h4" component="h1" gutterBottom>
        Money Report
      </Typography>
      <Typography color="text.secondary" mb={2}>
        Amounts are in Toman and show how customer balances changed: a payment adds, a sale takes
        away. Each one counts on the day it was booked.
      </Typography>
      <PeriodView url="reports/money" initial={initial}>
        {(report) => (
          <>
            {report.balance_differences.length > 0 && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                Today, the balance of these customers does not match their transactions. The report
                uses the transactions.
                {(showAll
                  ? report.balance_differences
                  : report.balance_differences.slice(0, SHOWN_DIFFERENCES)
                ).map((row) => (
                  <Typography key={row.user_id} variant="body2">
                    <Link component={RouterLink} to={`/users/${row.user_id}/statement`}>
                      Customer #{row.user_id}
                    </Link>
                    : balance {money(row.balance)}, transactions {money(row.transactions)}
                  </Typography>
                ))}
                {report.balance_differences.length > SHOWN_DIFFERENCES && (
                  <Button
                    variant="text"
                    color="inherit"
                    size="small"
                    onClick={() => setShowAll(!showAll)}
                  >
                    {showAll ? 'Show fewer' : `Show all ${report.balance_differences.length}`}
                  </Button>
                )}
              </Alert>
            )}
            <Grid container spacing={2}>
              <Grid item xs={12} md={7}>
                <Lines
                  title="In this period"
                  rows={[
                    ['Received', report.received],
                    ...report.received_by_account.map((row) => [
                      accountLabel(row),
                      row.amount,
                      'part'
                    ]),
                    ['Sales', report.sales],
                    ['Refunds of orders', report.refunds],
                    ['Bonuses', report.bonuses],
                    ['Adjustments', report.adjustments],
                    ['Total change', report.change, 'total']
                  ]}
                />
                <Lines
                  title="Not part of the total"
                  rows={[['Discounts given on orders', report.discounts]]}
                />
              </Grid>
              <Grid item xs={12} md={5}>
                <Lines
                  title="All balances together"
                  rows={[
                    ['At the start', report.opening],
                    ['Total change', report.change],
                    ['At the end', report.closing, 'total']
                  ]}
                />
                <Lines
                  title="At the end of the period"
                  rows={[
                    ['Customers have (credit)', report.customer_credit],
                    ['Customers owe (debt)', report.customer_debt],
                    ...(report.without_customer
                      ? [['Transactions of deleted customers', report.without_customer]]
                      : []),
                    ['Together', report.closing, 'total']
                  ]}
                />
              </Grid>
            </Grid>
          </>
        )}
      </PeriodView>
    </>
  );
};

export default MoneyReport;
