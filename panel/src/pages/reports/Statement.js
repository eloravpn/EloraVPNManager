import { Download } from '@mui/icons-material';
import {
  Alert,
  Box,
  Card,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  Typography
} from '@mui/material';
import Button from 'components/button';
import { useState } from 'react';
import { enumLabel } from 'components/variables';
import { useParams } from 'react-router-dom';
import { separateNum } from 'utils';
import { showMoment } from 'utils/moments';
import PeriodView from './PeriodView';
import { downloadCsv } from './periodUtils';

const PAGE = 50;
const ALL_TIME = { start_date: null, end_date: null };
const HEADERS = ['Date', 'Type', 'Reason', 'Plus', 'Minus', 'Balance', 'By'];
const money = (value) => separateNum(value, ',', '');
// Excel sorts Gregorian dates, whatever calendar the admin reads.
const fileTime = (row) =>
  row.created_at ? showMoment(row.created_at, { calendar: 'gregorian' }) : '';

export const statementCsv = ({ opening, rows, closing }) => [
  HEADERS,
  ['', '', 'Opening balance', '', '', opening, ''],
  ...rows.map((row) => [
    fileTime(row),
    row.type,
    row.reason,
    row.amount > 0 ? row.amount : '',
    row.amount < 0 ? -row.amount : '',
    row.balance,
    row.created_by
  ]),
  ['', '', 'Closing balance', '', '', closing, '']
];

const Rows = ({ statement }) => {
  const [page, setPage] = useState(0);
  const { opening, rows, closing, balance, difference } = statement;
  const isLastPage = (page + 1) * PAGE >= rows.length;

  const edge = (label, value) => (
    <TableRow>
      <TableCell colSpan={5} sx={{ fontWeight: 700 }}>
        {label}
      </TableCell>
      <TableCell align="right" sx={{ fontWeight: 700 }}>
        {money(value)}
      </TableCell>
      <TableCell />
    </TableRow>
  );

  return (
    <>
      {difference !== 0 && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          The balance of this customer today is {money(balance)}, but all transactions together make{' '}
          {money(balance - difference)}. The difference of {money(difference)} has no transaction.
        </Alert>
      )}
      <Card>
        <TableContainer>
          <Table size="small">
            <TableHead>
              <TableRow>
                {HEADERS.map((header) => (
                  <TableCell
                    key={header}
                    align={['Plus', 'Minus', 'Balance'].includes(header) ? 'right' : undefined}
                  >
                    {header}
                  </TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {page === 0 && edge('Opening balance', opening)}
              {rows.slice(page * PAGE, (page + 1) * PAGE).map((row) => (
                <TableRow key={row.id}>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>{showMoment(row.created_at)}</TableCell>
                  <TableCell>{enumLabel(row.type)}</TableCell>
                  <TableCell dir="auto" sx={{ minWidth: 200 }}>
                    {row.reason}
                  </TableCell>
                  <TableCell align="right">{row.amount > 0 ? money(row.amount) : ''}</TableCell>
                  <TableCell align="right">{row.amount < 0 ? money(-row.amount) : ''}</TableCell>
                  <TableCell
                    align="right"
                    sx={{ color: row.balance < 0 ? 'error.main' : undefined }}
                  >
                    {money(row.balance)}
                  </TableCell>
                  <TableCell>{row.created_by || '—'}</TableCell>
                </TableRow>
              ))}
              {isLastPage && edge('Closing balance', closing)}
            </TableBody>
          </Table>
        </TableContainer>
        <TablePagination
          component="div"
          count={rows.length}
          page={page}
          rowsPerPage={PAGE}
          rowsPerPageOptions={[PAGE]}
          onPageChange={(_, next) => setPage(next)}
        />
      </Card>
    </>
  );
};

const Statement = () => {
  const { id } = useParams();

  return (
    <>
      <Typography variant="h4" component="h1" gutterBottom>
        Statement
      </Typography>
      {/* the key starts over for another customer */}
      <PeriodView key={id} url={`users/${id}/statement`} initial={ALL_TIME}>
        {(statement) => (
          <>
            <Box display="flex" flexWrap="wrap" alignItems="center" gap={2} mb={2}>
              <Typography variant="h6" component="h2">
                <span dir="auto">{statement.name}</span> (#{statement.user_id})
              </Typography>
              <Button
                variant="outlined"
                icon={<Download />}
                onClick={() =>
                  downloadCsv(`statement-${statement.user_id}.csv`, statementCsv(statement))
                }
              >
                Export CSV
              </Button>
            </Box>
            <Rows statement={statement} />
            <Typography variant="body2" color="text.secondary" mt={1}>
              Amounts are in Toman. A dash under &quot;By&quot; means the customer, the system, or
              an admin from before names were stored.
            </Typography>
          </>
        )}
      </PeriodView>
    </>
  );
};

export default Statement;
