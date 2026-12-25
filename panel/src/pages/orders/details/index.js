import {
  Alert,
  Box,
  Card,
  Grid,
  Link,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography
} from '@mui/material';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import Loading from 'components/loading';
import Status from 'components/chip/Status';
import { enumLabel } from 'components/variables';
import { useEffect, useState } from 'react';
import { Link as RouterLink, useParams } from 'react-router-dom';
import { convertByteToInt, separateNum } from 'utils';
import { showMoment } from 'utils/moments';
import { priceOf } from '../rules';
import { orderHistory } from './history';

const time = (value) => (value ? showMoment(value) : '—');

const To = ({ to, children }) => (
  <Link component={RouterLink} to={to}>
    {children}
  </Link>
);

const AMOUNT = 'Amount (Toman)';
const alignOf = (header) => (header === AMOUNT ? 'right' : undefined);

const Section = ({ title, headers, rows, empty }) => (
  <Box mb={3}>
    <Typography variant="h6" component="h2" gutterBottom>
      {title}
    </Typography>
    {rows.length === 0 ? (
      <Typography color="text.secondary">{empty}</Typography>
    ) : (
      <Card>
        <TableContainer>
          <Table size="small" aria-label={title}>
            <TableHead>
              <TableRow>
                {headers.map((header) => (
                  <TableCell key={header} align={alignOf(header)}>
                    {header}
                  </TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {rows.map((cells, index) => (
                <TableRow key={index}>
                  {cells.map((cell, column) => (
                    <TableCell key={headers[column]} dir="auto" align={alignOf(headers[column])}>
                      {cell || '—'}
                    </TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      </Card>
    )}
  </Box>
);

const Details = ({ details }) => {
  const { order, payments, transactions, code } = details;
  const { user, account, service } = order;
  const price = priceOf(order);

  const facts = [
    [
      'Customer',
      user && (
        <>
          <span dir="auto">{[user.first_name, user.last_name].filter(Boolean).join(' ')}</span> (#
          {user.id}) · <To to={`/users/${user.id}/statement`}>Statement</To> ·{' '}
          <To to={`/orders?userId=${user.id}`}>Orders</To>
        </>
      )
    ],
    ['Service', service ? service.name : 'Custom, without a service'],
    [
      'Size',
      `${order.duration || 0} days, ${convertByteToInt(order.data_limit || 0).toFixed(1)} GB`
    ],
    ['Account', account && account.email],
    ['Price', separateNum(price.grossTotal)],
    ['Discount', separateNum(price.totalDiscount)],
    [
      'Discount code',
      code && `${code.code} (${separateNum(code.amount)})${code.returned_at ? ', given back' : ''}`
    ],
    ['Final price', separateNum(price.finalPayable)],
    ['Paid', separateNum(order.paid_amount)],
    ['Refunded after delivery', order.refunded_amount > 0 && separateNum(order.refunded_amount)]
  ];

  return (
    <>
      <Card sx={{ p: 2, mb: 3 }}>
        <Grid container spacing={2} component="dl" sx={{ my: 0 }}>
          {facts.map(([label, value]) => (
            <Grid item xs={12} sm={6} md={4} key={label}>
              <Typography component="dt" variant="body2" color="text.secondary">
                {label}
              </Typography>
              <Typography component="dd" sx={{ m: 0, overflowWrap: 'anywhere' }}>
                {value || '—'}
              </Typography>
            </Grid>
          ))}
        </Grid>
      </Card>
      <Section
        title="Payments"
        empty="No payment is linked to this order. It may have been paid from the balance."
        headers={['ID', 'Paid', AMOUNT, 'Status', 'Method', 'Bank account', 'Verified by']}
        rows={payments.map((row) => [
          row.id,
          time(row.paid_at),
          separateNum(row.total, ',', ''),
          enumLabel(row.status),
          enumLabel(row.method),
          [row.bank_name, row.card_number].filter(Boolean).join(' '),
          row.verified_by
        ])}
      />
      <Section
        title="Transactions"
        empty="No money has moved for this order."
        headers={['ID', 'Date', 'Type', AMOUNT, 'Reason', 'By']}
        rows={transactions.map((row) => [
          row.id,
          time(row.created_at),
          enumLabel(row.type),
          separateNum(row.amount, ',', ''),
          row.reason,
          row.created_by
        ])}
      />
      <Section
        title="History"
        headers={['Date', 'What happened', 'By']}
        rows={orderHistory(details).map((row) => [time(row.at), row.text, row.by])}
      />
    </>
  );
};

const OrderDetails = () => {
  const { id } = useParams();
  const [details, setDetails] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    setDetails(null);
    setFailed(false);
    HttpService()
      .get(`${api.orders}/${id}/details`)
      .then((res) => live && setDetails(res.data))
      .catch((err) => {
        if (!live) return;
        Http.error(err);
        setFailed(true);
      });
    return () => {
      live = false;
    };
  }, [id]);

  const status = details?.order.status;
  return (
    // one block: the page is a flex column and would squeeze the cards
    <Box>
      <Box display="flex" alignItems="center" gap={1} mb={2}>
        <Typography variant="h4" component="h1">
          Order #{id}
        </Typography>
        {status && <Status value={status} />}
      </Box>
      {failed && <Alert severity="error">The order could not be loaded.</Alert>}
      {!failed && !details && <Loading size={35} />}
      {details && <Details details={details} />}
    </Box>
  );
};

export default OrderDetails;
