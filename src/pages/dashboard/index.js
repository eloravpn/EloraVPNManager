import RefreshIcon from '@mui/icons-material/Refresh';
import { Box, Fade, Grid, IconButton, Skeleton, Typography } from '@mui/material';
import Card from 'components/card';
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
import { getReportAccount } from 'services/reportService';
import { getReportAccounts } from 'services/reportsService';
import { convertByteToInt, getBetweenDate, getDayPersian } from 'utils';
import { VersionInfo } from '../../components/version';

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

const KpiCard = ({ title, value, sub, loading }) => (
  <Card title={title}>
    {loading ? (
      <Skeleton width={90} height={40} />
    ) : (
      <Typography variant="body2" fontWeight={800} fontSize={25}>
        {value}
      </Typography>
    )}
    {sub && <Typography color="textSecondary">{sub}</Typography>}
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
  const { hostZones, isLoading, getHostZones } = useHostZones();

  // Latest selected range, so the auto-refresh keeps the user's choice instead of resetting to 24 H.
  const filterRef = useRef({ date: 24 });

  const fetchReport = useCallback(async (values) => {
    const range = buildRange(values);
    if (!range) return;
    setIsLoadingGetReport(true);
    try {
      const { data } = await getReportAccount({
        ...range,
        account_id: 0,
        host_zone_id: values.zone_id || 0
      });
      setReportHosts(data);
      setLabelReportHost(
        data.map((i) =>
          range.trunc === 'hour'
            ? dayjs.utc(i.date).tz('Asia/Tehran').format('HH:mm')
            : getDayPersian(dayjs.tz(i.date, 'Asia/Tehran').format('YYYY-MM-DD'))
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
    } finally {
      setIsLoadingGetReport(false);
    }
  }, []);

  const fetchKpis = useCallback(async () => {
    setIsLoadingKpis(true);
    try {
      const [accounts, pendingPayments, openOrders] = await Promise.all([
        getReportAccounts(),
        countOf(api.payments, { status: 'PENDING', verify: false, limit: 1 }),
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
      <Formik initialValues={{ zone_id: null, date: 24 }}>
        {({ values }) => (
          <Form>
            <Box>
              <Grid
                container
                display={'flex'}
                justifyContent={'center'}
                alignItems={'center'}
                marginBottom={2}
              >
                <FormObserver onChange={handleFilterChange} />
                <Box
                  mx={0.5}
                  display={'flex'}
                  justifyContent={'center'}
                  alignItems={'center'}
                  bgcolor={'#f6f6f6'}
                  borderRadius={50}
                  py={'auto'}
                >
                  <SelectBadge
                    mx={0.9}
                    px={0.9}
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
                  />
                </Box>
                {values.date === 4 && (
                  <Fade in={values.date === 4}>
                    <Box>
                      <Date
                        name="start_date"
                        label={'Start At'}
                        slotProps={{
                          textField: {
                            size: 'small',
                            style: { margin: 2 },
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
                            style: { margin: 2 },
                            variant: 'filled',
                            focused: true,
                            color: 'secondary'
                          }
                        }}
                      />
                    </Box>
                  </Fade>
                )}
                <Box display={'flex'} alignItems={'center'} ml={1}>
                  <Typography variant="caption" color="textSecondary" mr={0.5}>
                    {lastUpdated
                      ? `Updated ${lastUpdated.tz('Asia/Tehran').format('HH:mm')} (Tehran)`
                      : ''}
                  </Typography>
                  <IconButton size="small" aria-label="Refresh dashboard" onClick={refresh}>
                    <RefreshIcon fontSize="small" />
                  </IconButton>
                </Box>
              </Grid>
            </Box>
            <Grid container spacing={2}>
              {/* Key figures */}
              <Grid item xs={12} md={6} lg={3}>
                <KpiCard
                  title="Active Accounts"
                  loading={isLoadingKpis}
                  value={kpis.active}
                  sub={`of ${kpis.total} total (${kpis.total - kpis.active} disabled)`}
                />
              </Grid>
              <Grid item xs={12} md={6} lg={3}>
                <KpiCard
                  title="Pending Payments"
                  loading={isLoadingKpis}
                  value={kpis.pendingPayments}
                  sub="Waiting for verification"
                />
              </Grid>
              <Grid item xs={12} md={6} lg={3}>
                <KpiCard
                  title="Open Orders"
                  loading={isLoadingKpis}
                  value={kpis.openOrders}
                  sub="Not yet paid"
                />
              </Grid>
              <Grid item xs={12} md={6} lg={3}>
                <KpiCard
                  title="Traffic in Range"
                  loading={isLoadingGetReport}
                  value={`${(
                    convertByteToInt(totalUsage.download) + convertByteToInt(totalUsage.upload)
                  ).toFixed(2)} GB`}
                  sub={`Avg ${totalUsage.avg} active users per hour`}
                />
              </Grid>

              {/* Host and Zone Dashboard  */}
              <Grid item xs={12}>
                <Grid container spacing={2}>
                  <Grid item xs={12}>
                    <Card
                      title={
                        <>
                          <Grid container spacing={2}>
                            <Grid item xs={12} md={3}>
                              <Typography variant="h6">
                                {' '}
                                <Zone
                                  fullWidth={false}
                                  isLoading={isLoading}
                                  name={'zone_id'}
                                  options={[{ id: 0, name: 'All zones' }, ...hostZones]}
                                  input={<SecondarySelect fullWidth={false} />}
                                />
                              </Typography>
                            </Grid>
                            <Grid item xs={12} md={3}>
                              <Typography variant="h6">Avg Active User</Typography>
                              {isLoadingGetReport ? (
                                <Skeleton width={25} height={15} />
                              ) : (
                                <Typography>{totalUsage.avg}</Typography>
                              )}
                            </Grid>
                            <Grid item xs={12} md={3}>
                              <Typography variant="h6">Total Usage</Typography>
                              <Typography display={'flex'} alignItems={'center'}>
                                Download:
                                {isLoadingGetReport ? (
                                  <Skeleton width={35} height={15} sx={{ ml: 1 }} />
                                ) : (
                                  convertByteToInt(totalUsage.download).toFixed(2) + 'GB'
                                )}
                              </Typography>
                              <Typography display={'flex'} alignItems={'center'}>
                                Upload:{' '}
                                {isLoadingGetReport ? (
                                  <Skeleton width={35} height={15} sx={{ ml: 1 }} />
                                ) : (
                                  convertByteToInt(totalUsage.upload).toFixed(2) + 'GB'
                                )}
                              </Typography>
                            </Grid>
                            <Grid item xs={12} md={3}>
                              <Typography variant="h6">Panel Information</Typography>
                              <VersionInfo />
                            </Grid>
                          </Grid>
                        </>
                      }
                      sxContent={{
                        overflowY: 'scroll'
                      }}
                    >
                      <Mixed
                        isLoading={isLoadingGetReport}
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
                              data: reportHosts.map(({ upload }) =>
                                convertByteToInt(upload).toFixed(2)
                              ),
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
                          ...reportHosts.map(({ download }) =>
                            convertByteToInt(download).toFixed(2)
                          )
                        )}
                        height={350}
                      />
                    </Card>
                  </Grid>
                </Grid>
              </Grid>
            </Grid>
          </Form>
        )}
      </Formik>
    </>
  );
};

export default Dashboard;
