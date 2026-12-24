import RefreshIcon from '@mui/icons-material/Refresh';
import {
  Alert,
  Box,
  Button,
  Fade,
  Grid,
  IconButton,
  Link,
  Skeleton,
  Stack,
  Typography
} from '@mui/material';
import Card from 'components/card';
import { AttentionDot } from 'components/chip/Status';
import PageHeader from 'components/page_header';
import Mixed from 'components/chart/Mixed';
import SelectBadge from 'components/formik/badge';
import Date from 'components/formik/date_picker';
import FormObserver from 'components/formik/observer';
import Select from 'components/formik/select';
import SecondarySelect from 'components/formik/select/dashboardUI';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import dayjs from 'dayjs';
import { Form, Formik, useField, useFormikContext } from 'formik';
import useHostZones from 'hooks/useHostZones';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { getReportAccount } from 'services/reportService';
import { getReportAccounts } from 'services/reportsService';
import { convertByteToInt, getBetweenDate, getDayPersian } from 'utils';
import { VersionInfo } from '../../components/version';
import { tokens } from 'theme/tokens';

var utc = require('dayjs/plugin/utc');
var timezone = require('dayjs/plugin/timezone'); // dependent on utc plugin

dayjs.extend(utc);
dayjs.extend(timezone);

const REFRESH_MS = 600000;

const Zone = (props) => {
  const { setFieldValue } = useFormikContext();
  const [field] = useField(props.name);

  useEffect(() => {
    // Only seed an unset value. A plain falsy check treats the valid id 0 ("All zones") as unset,
    // so it re-set 0 on every render and, with `options` rebuilt each render, looped forever.
    if (field?.value == null) setFieldValue(props.name, props.options[0]?.id);
  }, [setFieldValue, props.name, props.options, field?.value]);

  return <Select {...props} />;
};

// Builds the query for the selected range. Returns null when a custom range is incomplete.
const buildRange = (values) => {
  const nowUtc = dayjs().utc();
  if (values.date === 24)
    return {
      start_date: nowUtc.subtract(24, 'hour').format('YYYY-MM-DD HH:mm'),
      end_date: nowUtc.format('YYYY-MM-DD HH:mm'),
      trunc: 'hour'
    };
  if (values.date === 1)
    return {
      end_date: dayjs().utc().format(),
      start_date: dayjs(dayjs().format('YYYY-MM-DD 00:00')).utc().format(),
      trunc: 'hour'
    };
  if (values.date === 7)
    return { end_date: getBetweenDate(1), start_date: getBetweenDate(7), trunc: 'day' };
  if (values.date >= 30)
    return {
      end_date: getBetweenDate(1),
      start_date: getBetweenDate(values.date),
      trunc: 'day'
    };
  if (values.date === 4) {
    if (!values.start_date || !values.end_date) return null;
    return {
      end_date: dayjs(values.end_date).format(`YYYY-MM-DD HH:mm`),
      start_date: dayjs(values.start_date).format(`YYYY-MM-DD HH:mm`),
      trunc: 'day'
    };
  }
  return null;
};

const countOf = async (endpoint, params) => {
  const { data } = await HttpService().get(endpoint, { params });
  return data.total ?? 0;
};

// Shown in place of a figure that failed to load, so a failed request never reads as a real 0.
const NO_VALUE = '—';

// Label small and muted, figure large: the number is what the eye should land on. The title sits
// in the content (not a CardHeader) so label, figure and note read as one tight group.
const KpiCard = ({ title, value, sub, loading, failed, to, attention }) => (
  <Card sx={{ height: '100%', minWidth: 0 }} sxContent={{ p: 2.5, '&:last-child': { pb: 2.5 } }}>
    <Typography component="h2" variant="subtitle2" color="textSecondary">
      <Box display="flex" alignItems="center" gap={1}>
        {attention && !failed && !loading && <AttentionDot />}
        {title}
        {to && (
          <Link component={RouterLink} to={to} sx={{ ml: 'auto', fontWeight: 600 }}>
            View
          </Link>
        )}
      </Box>
    </Typography>
    {loading ? (
      <Skeleton width={90} height={40} />
    ) : (
      <Typography
        variant="body2"
        color="textPrimary"
        fontWeight={700}
        fontSize={28}
        lineHeight={1.3}
        mt={0.5}
        sx={{ fontVariantNumeric: 'tabular-nums' }}
      >
        {failed ? NO_VALUE : value}
      </Typography>
    )}
    {failed && !loading ? (
      <Typography variant="caption" component="p" sx={{ color: tokens.errorStrong }}>
        Not loaded
      </Typography>
    ) : (
      sub && (
        <Typography variant="caption" component="p" color="textSecondary">
          {sub}
        </Typography>
      )
    )}
  </Card>
);

const Dashboard = () => {
  const [reportHosts, setReportHosts] = useState([]);
  const [labelReportHost, setLabelReportHost] = useState([]);
  const [totalUsage, setTotalUsage] = useState({ download: 0, upload: 0, avg: 0 });
  const [isLoadingGetReport, setIsLoadingGetReport] = useState(false);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [kpis, setKpis] = useState({ active: 0, total: 0, pendingPayments: 0, openOrders: 0 });
  const [isLoadingKpis, setIsLoadingKpis] = useState(false);
  const [reportError, setReportError] = useState(false);
  const [kpiError, setKpiError] = useState(false);
  const { hostZones, isLoading, getHostZones } = useHostZones();

  // Latest selected range, so the auto-refresh keeps the user's choice instead of resetting to 24 H.
  const filterRef = useRef({ date: 24 });

  const fetchReport = useCallback(async (values) => {
    const range = buildRange(values);
    if (!range) return;
    setIsLoadingGetReport(true);
    setReportError(false);
    try {
      const { data: newestFirst } = await getReportAccount({
        ...range,
        account_id: 0,
        host_zone_id: values.zone_id || 0
      });
      const data = [...newestFirst].reverse(); // the chart reads left to right
      setReportHosts(data);
      setLabelReportHost(
        data.map((i) =>
          range.trunc === 'hour'
            ? dayjs.utc(i.date).tz('Asia/Tehran').format('HH:mm')
            : getDayPersian(i.date.slice(0, 10), 'jYYYY/jM/jD')
        )
      );
      setTotalUsage({
        download: data.reduce((acc, curr) => acc + curr.download, 0),
        upload: data.reduce((acc, curr) => acc + curr.upload, 0),
        avg:
          data.length > 0
            ? (data.reduce((acc, curr) => acc + curr.count, 0) / data.length).toFixed(0)
            : 0
      });
      setLastUpdated(dayjs());
    } catch (e) {
      console.log(e);
      setReportError(true);
      setReportHosts([]);
      setLabelReportHost([]);
    } finally {
      setIsLoadingGetReport(false);
    }
  }, []);

  const fetchKpis = useCallback(async () => {
    setIsLoadingKpis(true);
    setKpiError(false);
    try {
      const [accounts, pendingPayments, openOrders] = await Promise.all([
        getReportAccounts(),
        countOf(api.payments, { status: 'PENDING', limit: 1 }),
        countOf(api.orders, { status: 'OPEN', limit: 1 })
      ]);
      setKpis({
        active: accounts.active ?? 0,
        total: accounts.total ?? 0,
        pendingPayments,
        openOrders
      });
    } catch (e) {
      console.log(e);
      setKpiError(true);
    } finally {
      setIsLoadingKpis(false);
    }
  }, []);

  const refresh = useCallback(() => {
    fetchReport(filterRef.current);
    fetchKpis();
  }, [fetchReport, fetchKpis]);

  useEffect(() => {
    refresh();
    getHostZones();
    const timer = setInterval(refresh, REFRESH_MS);
    return () => clearInterval(timer);
  }, [refresh, getHostZones]);

  const handleFilterChange = (values) => {
    filterRef.current = values;
    fetchReport(values);
  };

  return (
    <>
      <PageHeader title="Dashboard" />
      <Formik initialValues={{ zone_id: null, date: 24 }}>
        {({ values }) => (
          <Form>
            <FormObserver onChange={handleFilterChange} />
            {/* Page rhythm: 24px between sections, 16px inside a section. */}
            <Stack spacing={3}>
              {/* Toolbar: range controls lead on the left; freshness and refresh sit on the right. */}
              <Box
                display="flex"
                flexWrap="wrap"
                alignItems="center"
                justifyContent="space-between"
                gap={1}
              >
                <Box display="flex" flexWrap="wrap" alignItems="center" gap={1}>
                  <Box display="flex" alignItems="center" bgcolor={tokens.subtle} borderRadius={50}>
                    <SelectBadge
                      px={{ xs: 0.5, sm: 0.9 }}
                      py={0.5}
                      width={'auto'}
                      borderRadius={50}
                      options={[
                        { name: '24 H', id: 24 },
                        { name: '1 Day', id: 1 },
                        { name: '1 Week', id: 7 },
                        { name: '1 Month', id: 30 },
                        { name: 'Custom', id: 4 }
                      ]}
                      name="date"
                      aria-label="Time range"
                    />
                  </Box>
                  {values.date === 4 && (
                    <Fade in={values.date === 4}>
                      <Box display="flex" flexWrap="wrap" gap={1}>
                        <Date
                          name="start_date"
                          label={'Start At'}
                          slotProps={{
                            textField: {
                              size: 'small',
                              variant: 'filled',
                              focused: true,
                              color: 'secondary'
                            }
                          }}
                        />
                        <Date
                          name="end_date"
                          label={'End At'}
                          slotProps={{
                            textField: {
                              size: 'small',
                              variant: 'filled',
                              focused: true,
                              color: 'secondary'
                            }
                          }}
                        />
                      </Box>
                    </Fade>
                  )}
                </Box>
                <Box display="flex" alignItems="center" ml="auto">
                  {lastUpdated && (
                    <Typography variant="caption" color="textSecondary" mr={0.5}>
                      {`Updated ${lastUpdated.tz('Asia/Tehran').format('HH:mm')} (Tehran)`}
                    </Typography>
                  )}
                  <IconButton
                    aria-label="Refresh dashboard"
                    onClick={refresh}
                    sx={{ '@media (pointer: coarse)': { width: 44, height: 44 } }}
                  >
                    <RefreshIcon fontSize="small" />
                  </IconButton>
                </Box>
              </Box>

              {(kpiError || reportError) && (
                <Alert
                  severity="error"
                  action={
                    <Button
                      color="inherit"
                      size="small"
                      onClick={refresh}
                      disabled={isLoadingKpis || isLoadingGetReport}
                    >
                      Retry
                    </Button>
                  }
                >
                  {kpiError && reportError
                    ? 'Dashboard data could not be loaded. Figures marked "Not loaded" are unknown, not zero.'
                    : kpiError
                      ? 'Account, payment and order counts could not be loaded. They are unknown, not zero.'
                      : 'The traffic report could not be loaded for this range and zone.'}
                </Alert>
              )}

              {/* Key figures. The Box keeps Stack's child margin reset off the Grid, whose negative
                  margins create the gutters. */}
              <Box>
                <Grid container spacing={2}>
                  <Grid item xs={12} sm={6} lg={3}>
                    <KpiCard
                      title="Active accounts"
                      loading={isLoadingKpis}
                      failed={kpiError}
                      value={kpis.active}
                      sub={`of ${kpis.total} total (${kpis.total - kpis.active} disabled), test accounts not counted`}
                    />
                  </Grid>
                  <Grid item xs={12} sm={6} lg={3}>
                    <KpiCard
                      title="Pending payments"
                      loading={isLoadingKpis}
                      failed={kpiError}
                      value={kpis.pendingPayments}
                      attention={kpis.pendingPayments > 0}
                      to="/payments?status=PENDING"
                      sub="Waiting for your decision"
                    />
                  </Grid>
                  <Grid item xs={12} sm={6} lg={3}>
                    <KpiCard
                      title="Open orders"
                      loading={isLoadingKpis}
                      failed={kpiError}
                      value={kpis.openOrders}
                      to="/orders?status=OPEN"
                      sub="Not yet paid"
                    />
                  </Grid>
                  <Grid item xs={12} sm={6} lg={3}>
                    <KpiCard
                      title="Traffic in range"
                      loading={isLoadingGetReport}
                      failed={reportError}
                      value={`${(
                        convertByteToInt(totalUsage.download) + convertByteToInt(totalUsage.upload)
                      ).toFixed(2)} GB`}
                      sub={`Avg ${totalUsage.avg} active users per hour`}
                    />
                  </Grid>
                </Grid>
              </Box>

              {/* Traffic: the chart's own header holds only what scopes or summarises the chart. */}
              <Card
                title="Traffic"
                subheader={
                  isLoadingGetReport ? (
                    <Skeleton width={180} height={20} />
                  ) : reportError ? (
                    `Download ${NO_VALUE} · Upload ${NO_VALUE}`
                  ) : (
                    `Download ${convertByteToInt(totalUsage.download).toFixed(2)} GB · Upload ${convertByteToInt(totalUsage.upload).toFixed(2)} GB`
                  )
                }
                action={
                  <Zone
                    fullWidth={false}
                    isLoading={isLoading}
                    name={'zone_id'}
                    options={[{ id: 0, name: 'All zones' }, ...hostZones]}
                    input={<SecondarySelect fullWidth={false} />}
                  />
                }
              >
                <Mixed
                  isLoading={isLoadingGetReport}
                  error={reportError}
                  count
                  type={'area'}
                  data={{
                    labels: labelReportHost,
                    data: [
                      {
                        type: 'column',
                        data: reportHosts.map(({ download }) =>
                          convertByteToInt(download).toFixed(2)
                        ),
                        name: 'Download'
                      },
                      {
                        type: 'column',
                        data: reportHosts.map(({ upload }) => convertByteToInt(upload).toFixed(2)),
                        name: 'Upload'
                      },
                      {
                        type: 'line',
                        data: reportHosts.map(({ count }) => count),
                        name: 'Count'
                      }
                    ]
                  }}
                  max={Math.max(
                    0,
                    ...reportHosts.map(({ download }) => convertByteToInt(download).toFixed(2))
                  )}
                  height={350}
                />
              </Card>

              {/* Panel version is reference info, not a metric: a quiet footer, not a dashboard column. */}
              <VersionInfo />
            </Stack>
          </Form>
        )}
      </Formik>
    </>
  );
};

export default Dashboard;
