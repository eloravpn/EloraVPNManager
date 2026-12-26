import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import {
  Button,
  Card,
  CardContent,
  Grid,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  Typography
} from '@mui/material';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import { getOffer, getOfferResults } from 'services/discountService';
import { separateNum } from 'utils';
import { showMoment } from 'utils/moments';

const PAGE = 20;
const money = (n) => separateNum(n, ',', '');

const Stat = ({ label, value }) => (
  <Grid item xs={6} md={3}>
    <Card>
      <CardContent>
        <Typography variant="caption" color="text.secondary">
          {label}
        </Typography>
        <Typography variant="h5">{value}</Typography>
      </CardContent>
    </Card>
  </Grid>
);

const DiscountResults = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [offer, setOffer] = useState(null);
  const [results, setResults] = useState(null);
  const [page, setPage] = useState(0);
  const [uses, setUses] = useState({ uses: [], total: 0 });

  useEffect(() => {
    Promise.all([getOffer(id), getOfferResults(id)])
      .then(([o, r]) => {
        setOffer(o);
        setResults(r);
      })
      .catch((err) => Http.error(err));
  }, [id]);

  useEffect(() => {
    HttpService()
      .get(`${api.discounts}/${id}/uses`, { params: { offset: page * PAGE, limit: PAGE } })
      .then(({ data }) => setUses(data))
      .catch((err) => Http.error(err));
  }, [id, page]);

  if (!results) return null;

  return (
    <>
      <Typography variant="h4" component="h1" gutterBottom>
        {offer?.name}
      </Typography>
      <Button
        variant="outlined"
        onClick={() => navigate('/discounts')}
        sx={{ mb: 1, display: 'flex', mr: 'auto' }}
      >
        Back to discount codes
      </Button>
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Stat label="Uses" value={money(results.uses)} />
        <Stat label="Customers" value={money(results.customers)} />
        <Stat label="First-time buyers" value={money(results.first_time_buyers)} />
        <Stat label="List price total" value={money(results.gross)} />
        <Stat label="Discount given" value={money(results.code_discount)} />
        <Stat label="Amount received" value={money(results.paid)} />
        {results.codes_sent !== null && results.codes_sent !== undefined && (
          <>
            <Stat label="Codes sent" value={money(results.codes_sent)} />
            <Stat label="Codes used" value={`${results.codes_used_percent}%`} />
          </>
        )}
      </Grid>
      <Card>
        <TableContainer>
          <Table size="small">
            <TableHead>
              <TableRow>
                {['Date', 'Customer', 'Order', 'Service', 'Code'].map((h) => (
                  <TableCell key={h}>{h}</TableCell>
                ))}
                {['Discount (Toman)', 'Paid (Toman)'].map((h) => (
                  <TableCell key={h} align="right">
                    {h}
                  </TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {uses.uses.map((u) => (
                <TableRow key={u.id}>
                  <TableCell>{showMoment(u.created_at)}</TableCell>
                  <TableCell>{u.customer || '—'}</TableCell>
                  <TableCell>{u.order_id ? `#${u.order_id}` : '—'}</TableCell>
                  <TableCell>{u.service || '—'}</TableCell>
                  <TableCell sx={{ fontFamily: 'monospace' }}>{u.code}</TableCell>
                  <TableCell align="right">{money(u.code_discount)}</TableCell>
                  <TableCell align="right">{money(u.paid)}</TableCell>
                </TableRow>
              ))}
              {uses.uses.length === 0 && (
                <TableRow>
                  <TableCell colSpan={7}>No uses yet</TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </TableContainer>
        <TablePagination
          component="div"
          count={uses.total}
          page={page}
          rowsPerPage={PAGE}
          rowsPerPageOptions={[PAGE]}
          onPageChange={(_, p) => setPage(p)}
        />
      </Card>
    </>
  );
};

export default DiscountResults;
