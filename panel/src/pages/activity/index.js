import { FilterList, Refresh, SearchRounded } from '@mui/icons-material';
import {
  Autocomplete,
  Box,
  Card,
  CardActionArea,
  Divider,
  IconButton,
  InputAdornment,
  OutlinedInput,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField as MuiTextField,
  Typography,
  useMediaQuery
} from '@mui/material';
import Button from 'components/button';
import Chip from 'components/chip';
import FilterDrawer from 'components/filter_drawer';
import DatePicker from 'components/formik/date_picker';
import Select from 'components/formik/select';
import TextField from 'components/formik/textfield';
import LoadError from 'components/grid_data/LoadError';
import Loading from 'components/loading';
import PageHeader from 'components/page_header';
import Tabs from 'components/tabs';
import Tooltip from 'components/tooltip';
import dayjs from 'dayjs';
import { Formik } from 'formik';
import debounce from 'lodash.debounce';
import UserSelect from 'pages/components/select/users';
import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { getActivity, getActivityActions } from 'services/activityService';
import { showMoment } from 'utils/moments';
import Details from './Details';
import { RESULTS, actorText, toQuery, usesDefaultPeriod } from './activityFormat';

const TABS = [
  { id: 'event', name: 'Business events' },
  { id: 'bot', name: 'Bot activity' },
  { id: null, name: 'All' }
];
const ANY = { id: null, name: 'All' };
const ACTORS = [
  ANY,
  { id: 'customer', name: 'Customer' },
  { id: 'admin', name: 'Admin' },
  { id: 'system', name: 'System' }
];
const RESULT_OPTIONS = [ANY, ...Object.entries(RESULTS).map(([id, { name }]) => ({ id, name }))];
const DRAWER_FILTERS = {
  actor_type: null,
  result: null,
  order_id: '',
  payment_id: '',
  account_id: '',
  start_date: null,
  end_date: null
};

const day = (value) => dayjs(value).format('YYYY-MM-DD');
const describe = (filters) => {
  const { start_date: start, end_date: end } = filters;
  const period = usesDefaultPeriod(filters)
    ? 'Last 30 days'
    : [start && `From ${day(start)}`, end && `To ${day(end)}`].filter(Boolean).join(' ') ||
      'All dates';
  return [
    period,
    ACTORS.find(({ id }) => id && id === filters.actor_type)?.name,
    RESULTS[filters.result]?.name,
    filters.order_id && `Order #${filters.order_id}`,
    filters.payment_id && `Payment #${filters.payment_id}`,
    filters.account_id && `Account #${filters.account_id}`
  ]
    .filter(Boolean)
    .join(', ');
};

const Result = ({ value }) =>
  RESULTS[value]?.color ? (
    <Chip size="small" color={RESULTS[value].color} label={RESULTS[value].name} sx={{ m: 0 }} />
  ) : null;

const Event = ({ row, label }) => (
  <Stack direction="row" alignItems="center" flexWrap="wrap" gap={1}>
    <span>{label}</span>
    <Result value={row.result} />
  </Stack>
);

const customerOf = (row) => row.user_name || (row.telegram_id ? `#${row.telegram_id}` : '—');

const Rows = ({ rows, labelOf, onOpen }) => {
  const isWide = useMediaQuery('(min-width:600px)');

  if (!isWide) {
    return (
      <Stack component="ul" spacing={1} sx={{ listStyle: 'none', p: 0, m: 0 }}>
        {rows.map((row) => (
          <Card component="li" key={row.id}>
            <CardActionArea onClick={() => onOpen(row)} sx={{ p: 2 }}>
              <Box display="flex" justifyContent="space-between" gap={1}>
                <Typography component="div" fontWeight={600}>
                  <Event row={row} label={labelOf(row)} />
                </Typography>
                <Typography variant="caption" color="text.secondary" flexShrink={0}>
                  {showMoment(row.created_at)}
                </Typography>
              </Box>
              <Typography variant="body2" dir="auto" sx={{ overflowWrap: 'anywhere' }}>
                {row.summary}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                <bdi>{customerOf(row)}</bdi>, by <bdi>{actorText(row)}</bdi>
              </Typography>
            </CardActionArea>
          </Card>
        ))}
      </Stack>
    );
  }

  return (
    <Card>
      <TableContainer>
        <Table size="small" aria-label="Activity">
          <TableHead>
            <TableRow>
              {['Time', 'Customer', 'Event', 'Details', 'By'].map((name) => (
                <TableCell key={name}>{name}</TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((row) => (
              // the button in the row is for the keyboard and for screen readers
              <TableRow key={row.id} hover onClick={() => onOpen(row)} sx={{ cursor: 'pointer' }}>
                <TableCell sx={{ whiteSpace: 'nowrap' }}>{showMoment(row.created_at)}</TableCell>
                <TableCell>
                  <bdi>{customerOf(row)}</bdi>
                </TableCell>
                <TableCell>
                  <Stack direction="row" alignItems="center" flexWrap="wrap" gap={1}>
                    <Box
                      component="button"
                      type="button"
                      sx={{
                        all: 'unset',
                        cursor: 'pointer',
                        '&:focus-visible': {
                          outline: '2px solid var(--elora-primary)',
                          outlineOffset: 2
                        }
                      }}
                    >
                      {labelOf(row)}
                    </Box>
                    <Result value={row.result} />
                  </Stack>
                </TableCell>
                <TableCell sx={{ minWidth: 240, overflowWrap: 'anywhere' }}>
                  <bdi>{row.summary}</bdi>
                </TableCell>
                <TableCell>
                  <bdi>{actorText(row)}</bdi>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
    </Card>
  );
};

const Activity = () => {
  const filterRef = useRef();
  const requestRef = useRef(0);
  const [filters, setFilters] = useState({ kind: 'event', ...DRAWER_FILTERS });
  const [actions, setActions] = useState([]);
  // query: what the rows answer, so older ones belong to the same search
  const [list, setList] = useState({ rows: [], next: null, query: null });
  const [state, setState] = useState('loading'); // loading, ready or failed
  const [cleared, setCleared] = useState(0);
  const [shown, setShown] = useState({ row: null, open: false });

  const load = useCallback((query, cursor) => {
    const request = ++requestRef.current;
    setState('loading');
    getActivity(cursor ? { ...query, cursor } : query)
      .then(({ items, next }) => {
        if (request !== requestRef.current) return;
        setList((prev) => ({ rows: cursor ? [...prev.rows, ...items] : items, next, query }));
        setState('ready');
      })
      .catch(() => request === requestRef.current && setState('failed'));
  }, []);

  const start = useCallback(() => {
    setList({ rows: [], next: null, query: null });
    load(toQuery(filters));
  }, [filters, load]);

  useEffect(() => {
    start();
  }, [start]);

  useEffect(() => {
    // without the names the log still works: the codes are shown
    getActivityActions()
      .then(setActions)
      .catch(() => {});
  }, []);

  const change = useCallback((values) => setFilters((prev) => ({ ...prev, ...values })), []);
  const search = useMemo(() => debounce((q) => change({ q: q.trim() }), 500), [change]);
  useEffect(() => () => search.cancel(), [search]);

  const labels = useMemo(
    () => Object.fromEntries(actions.map(({ action, label }) => [action, label])),
    [actions]
  );
  const labelOf = (row) => labels[row.action] || row.action;
  const { rows, next, query } = list;
  const loadOlder = () => load(query, next);
  const clear = () => {
    change(DRAWER_FILTERS);
    setCleared((prev) => prev + 1);
  };
  const isFiltered = Object.keys(DRAWER_FILTERS).some((name) => filters[name]);

  return (
    <>
      <FilterDrawer
        key={cleared} // cleared on the page: start with empty fields
        ref={filterRef}
        gridRef={{ current: { mergeFilters: change } }}
        initialValues={DRAWER_FILTERS}
      >
        <Select name="actor_type" label="Done by" options={ACTORS} />
        <Select name="result" label="Result" options={RESULT_OPTIONS} />
        <TextField id="activity-order" name="order_id" label="Order ID" type="number" />
        <TextField id="activity-payment" name="payment_id" label="Payment ID" type="number" />
        <TextField id="activity-account" name="account_id" label="Account ID" type="number" />
        <DatePicker day name="start_date" label="From" />
        <DatePicker day name="end_date" label="To (included)" />
      </FilterDrawer>
      <Details
        {...shown}
        label={shown.row ? labelOf(shown.row) : ''}
        onClose={() => setShown((prev) => ({ ...prev, open: false }))}
      />

      <PageHeader title="Activity Log" />
      <Box display="flex" flexWrap="wrap" alignItems="center" gap={1}>
        <OutlinedInput
          type="search"
          size="small"
          placeholder="Search"
          inputProps={{ 'aria-label': 'Search', maxLength: 200, dir: 'auto' }}
          onChange={(e) => search(e.target.value)}
          startAdornment={
            <InputAdornment position="start">
              <SearchRounded />
            </InputAdornment>
          }
          sx={{ flex: '1 1 200px', maxWidth: { sm: 280 } }}
        />
        <Box flex="1 1 180px" maxWidth={{ sm: 260 }}>
          <Formik initialValues={{ user_id: null }} onSubmit={() => {}}>
            <UserSelect
              name="user_id"
              label="Customer"
              onChange={(user) => change({ user_id: user?.id ?? null })}
            />
          </Formik>
        </Box>
        <Autocomplete
          size="small"
          options={actions.filter(({ kind }) => !filters.kind || kind === filters.kind)}
          getOptionLabel={({ label }) => label}
          value={actions.find(({ action }) => action === filters.action) || null}
          onChange={(_, option) => change({ action: option?.action ?? null })}
          renderInput={(params) => <MuiTextField {...params} label="Event" />}
          sx={{ flex: '1 1 180px', maxWidth: { sm: 260 } }}
        />
        <Box ml="auto" display="flex">
          <Tooltip title="Refresh">
            <IconButton onClick={start} aria-label="Refresh">
              <Refresh />
            </IconButton>
          </Tooltip>
          <Tooltip title="Filters">
            <IconButton onClick={() => filterRef.current.onChange()} aria-label="Filters">
              <FilterList />
            </IconButton>
          </Tooltip>
        </Box>
      </Box>
      <Tabs
        label="Kind of activity"
        tabs={TABS}
        value={filters.kind}
        onChange={(_, kind) => change({ kind, action: null })}
      />
      <Divider />
      <Box display="flex" flexWrap="wrap" alignItems="center" gap={1} my={1} minHeight={40}>
        <Typography variant="body2" color="text.secondary">
          {describe(filters)}
        </Typography>
        {isFiltered && (
          <Button size="small" variant="text" onClick={clear}>
            Clear filters
          </Button>
        )}
      </Box>

      {rows.length > 0 && (
        <Rows rows={rows} labelOf={labelOf} onOpen={(row) => setShown({ row, open: true })} />
      )}
      {state === 'ready' && rows.length === 0 && (
        <Typography color="text.secondary" textAlign="center" py={4}>
          No activity found
        </Typography>
      )}
      <Box display="flex" flexDirection="column" alignItems="center" my={2}>
        {state === 'failed' && (
          <LoadError hasRows={rows.length > 0} onRetry={rows.length ? loadOlder : start} />
        )}
        {state === 'loading' && <Loading size={35} />}
        {state === 'ready' && next && (
          <Button variant="outlined" onClick={loadOlder}>
            Load older
          </Button>
        )}
      </Box>
    </>
  );
};

export default memo(Activity);
