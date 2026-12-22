import { DataGrid, GridActionsCellItem } from '@mui/x-data-grid';
import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useState,
  useRef,
  memo
} from 'react';
import Icon from '../icon';
import { convertByteToInt, getDayPersian, separateNum } from '../../utils';
import HttpService from '../httpService';
import Http from '../httpService/Http';
import Search from './Search';
import CustomNoRowsOverlay from './CustomNoRowsOverlay';
import Menu from '../menu';
import {
  AddCard,
  ArrowDropDown,
  ArrowDropUp,
  CardGiftcard,
  CurrencyBitcoin,
  EditNote,
  MonetizationOn,
  NotInterested,
  Payment,
  ShoppingCart,
  TaskAlt
} from '@mui/icons-material';
import Chip from 'components/chip';
import Progress from 'components/progress';
import dayjs from 'dayjs';
import Tooltip from 'components/tooltip';
import { Link, Stack, Typography } from '@mui/material';
import { Link as RouterLink } from 'react-router-dom';

const style = {
  boxShadow:
    'rgba(145, 158, 171, 0.2) 0px 0px 2px 0px, rgba(145, 158, 171, 0.12) 0px 12px 24px -4px',
  borderRadius: '16px',
  color: 'rgb(33, 43, 54)',
  backgroundColor: 'rgb(255, 255, 255)',
  border: 'none',

  '& .super-app-theme--header': {
    backgroundColor: 'rgb(244, 246, 248)'
  },
  '& .super-app-theme--header:first-of-type': {
    borderTopLeftRadius: '8px',
    borderBottomLeftRadius: '8px'
  },
  '& .super-app-theme--header:last-child': {
    borderTopRightRadius: '8px',
    borderBottomStartRadius: '8px'
  },
  // Row actions stay on screen when a wide table scrolls sideways.
  '& .MuiDataGrid-cell[data-field="actions"]': {
    position: 'sticky',
    right: 0,
    zIndex: 1,
    backgroundColor: 'rgb(255, 255, 255)'
  }
};
const rowPerPage = [10, 20, 30];
const CustomGrid = forwardRef(
  (
    {
      columns,
      rowActions = [],
      paginateServ,
      showFilter,
      url,
      name,
      moreActions,
      sortItem,
      propsFilter,
      defaultSort,
      tabsName,
      tabs,
      searchChildren,
      onRowsChange
    },
    ref
  ) => {
    const [filters, setFilters] = useState(propsFilter);

    useImperativeHandle(ref, () => ({
      editRow(row) {
        setRows((prev) => prev.map((item) => (item.id === row.id ? row : item)));
      },
      deleteRow(row) {
        setRows((prev) => prev.filter((i) => i.id !== row.id));
        setRowsState((prev) => Math.max(0, (Number(prev) || 0) - 1));
      },
      createRow(row) {
        setRows((prev) => [row, ...prev]);
        setRowsState((prev) => (Number(prev) || 0) + 1);
      },
      changeStatus(newData) {
        setRows(newData);
      },
      filters(filters) {
        setFilters(filters);
      },
      // Merge instead of replace, so a drawer submit keeps the active tab.
      mergeFilters(partial) {
        setFilters((prev) => ({ ...(prev || {}), ...partial }));
      },
      refresh() {
        getDataRef.current?.();
      }
    }));
    const getDataRef = useRef();
    const requestIdRef = useRef(0);

    const menuRef = useRef();

    const [search, setSearch] = useState({
      q: null,
      sort: defaultSort ? defaultSort.value : 'expire',
      ASC: defaultSort.ASC
    });
    const [rows, setRows] = useState([]);
    // Lets a page react to loaded rows (e.g. auto-refresh while something is sending).
    useEffect(() => {
      onRowsChange?.(rows);
    }, [rows, onRowsChange]);
    const [row, setRow] = useState(null);
    const [isLoading, setLoading] = useState(true);
    const [rowsState, setRowsState] = useState(0);
    const [paginationModel, setPaginationModel] = useState({
      page: 0,
      pageSize: 10,
      offset: 0
    });

    const handlePrice = useCallback(({ row }, field) => {
      return separateNum(row[field]);
    }, []);

    const handleDate = useCallback(({ row }, field) => {
      return getDayPersian(row[field]);
    }, []);

    const handleBadge = useCallback(({ row }, field) => {
      return (
        row[field] &&
        row[field].map((i) => <Chip label={i.name || i} size="small" color="primary" />)
      );
    }, []);

    const setFullName = useCallback(({ row }, field) => {
      return row[field[0]][field[1]];
    }, []);

    const handleStatus = useCallback(({ row }, field) => {
      return row[field] ? <TaskAlt color="primary" /> : <NotInterested color="error" />;
    }, []);

    const handleMultiBadge = useCallback(({ row }, field) => {
      return JSON.parse(field).map((item, idx) =>
        row[item.name] ? (
          <Tooltip key={idx} title={item.headerName || item.name}>
            <Chip
              label={row[item.name] || row[item]}
              size="small"
              color={item.color}
              variant={'chip'}
            />
          </Tooltip>
        ) : null
      );
    }, []);

    const handleProgress = useCallback(({ row }, field) => {
      const value = JSON.parse(field);

      return (
        <Progress
          secondaryLabel={
            row[value[2]]
              ? `${convertByteToInt(row[value[0]]).toFixed(
                  2
                )}/${convertByteToInt(row[value[2]]).toFixed(0)} GB (${(row[value[1]] ?? 0).toFixed(0)}%)`
              : `${convertByteToInt(row[value[0]]).toFixed(2)} GB · Unlimited`
          }
          value={row[value[1]]}
        />
      );
    }, []);

    // Signed money: red for debt, muted for zero.
    const handleBalance = useCallback(({ row }, field) => {
      const value = Number(row[field]) || 0;
      return (
        <Typography
          component={'span'}
          variant="body2"
          sx={{ fontVariantNumeric: 'tabular-nums', fontWeight: value < 0 ? 600 : 400 }}
          color={value < 0 ? 'error.main' : value > 0 ? 'text.primary' : 'text.disabled'}
        >
          {separateNum(value, ',', '')}
        </Typography>
      );
    }, []);

    // Name over its Telegram handle; the tooltip keeps every contact field reachable.
    const handleUser = useCallback(({ row }) => {
      const name = [row.first_name, row.last_name].filter(Boolean).join(' ') || row.full_name;
      const handle = row.telegram_username
        ? `@${row.telegram_username}`
        : row.telegram_chat_id || row.username;
      const contact = [
        row.username && `Username: ${row.username}`,
        row.telegram_username && `Telegram: @${row.telegram_username}`,
        row.telegram_chat_id && `Chat ID: ${row.telegram_chat_id}`
      ].filter(Boolean);
      return (
        <Tooltip title={contact.length ? contact.map((c) => <div key={c}>{c}</div>) : ''}>
          <Stack minWidth={0}>
            <Typography variant="body2" fontWeight={500} noWrap>
              {name || 'No name'}
            </Typography>
            {handle && (
              <Typography variant="caption" color="text.secondary" noWrap>
                {handle}
              </Typography>
            )}
          </Stack>
        </Tooltip>
      );
    }, []);

    const handleReferrer = useCallback(({ row }) => {
      if (!row.referral_user_id) {
        return (
          <Typography component={'span'} variant="body2" color="text.disabled">
            —
          </Typography>
        );
      }
      return (
        <Stack minWidth={0}>
          <Typography variant="body2" noWrap>
            {row.referrer_name || 'Unknown user'}
          </Typography>
          <Typography variant="caption" color="text.secondary">
            #{row.referral_user_id}
          </Typography>
        </Stack>
      );
    }, []);

    // Non-negative amount or count; zero shown muted so real values stand out.
    const handleAmount = useCallback(({ row }, field) => {
      const value = Number(row[field]) || 0;
      return (
        <Typography
          component={'span'}
          variant="body2"
          sx={{ fontVariantNumeric: 'tabular-nums' }}
          color={value ? 'text.primary' : 'text.disabled'}
        >
          {value ? separateNum(value, ',', '') : '0'}
        </Typography>
      );
    }, []);

    // "active / total" accounts, linking to the user's accounts list.
    const handleAccounts = useCallback(({ row }) => {
      const total = Number(row.total_accounts ?? row.accounts?.length ?? 0);
      const active = Number(row.active_accounts ?? 0);
      if (!total) {
        return (
          <Typography component={'span'} variant="body2" color="text.disabled">
            None
          </Typography>
        );
      }
      return (
        <Tooltip title={`${active} active of ${total} accounts`}>
          <Link
            component={RouterLink}
            to={`/accounts?userId=${row.id}`}
            underline="hover"
            onClick={(e) => e.stopPropagation()}
            sx={{ fontVariantNumeric: 'tabular-nums' }}
          >
            <Typography
              component={'span'}
              variant="body2"
              fontWeight={600}
              color={active ? 'success.main' : 'text.secondary'}
            >
              {active}
            </Typography>
            <Typography component={'span'} variant="body2" color="text.secondary">
              {` / ${total}`}
            </Typography>
          </Link>
        </Tooltip>
      );
    }, []);

    const handleDataLimit = useCallback(({ row }, field) => {
      return convertByteToInt(row[field]).toFixed(2);
    }, []);

    const handleProgressDay = useCallback(({ row }, field) => {
      if (!row.expired_at) return <Progress firstLabel="" secondaryLabel="Never" value={0} />;
      var now = dayjs();
      var start = dayjs(row.start_at || row.modified_at);
      var end = dayjs(row.expired_at);
      const dayRemaining = Math.ceil(end.diff(now) / (1000 * 3600 * 24));
      const totalDays = Math.ceil(end.diff(start) / (1000 * 3600 * 24));
      const t = totalDays - dayRemaining;
      const calcPercentUsage = (100 * t) / totalDays;

      return (
        <Tooltip
          title={
            <>
              {`Start at: ${getDayPersian(row.start_at)}`}
              <br />
              {`Expire at: ${getDayPersian(row.expired_at)}`}
            </>
          }
        >
          <Progress
            firstLabel={``}
            secondaryLabel={`${dayRemaining < 0 ? 'Expired' : dayRemaining} ${dayRemaining > 0 ? 'Day' : ''}`}
            value={dayRemaining > 0 ? calcPercentUsage : 100}
          />
        </Tooltip>
      );
    }, []);

    const handleOrderStatus = useCallback(({ row }, field) => {
      const handleColor = () =>
        (row[field] === 'OPEN' && 'info') ||
        (row[field] === 'PENDING' && 'success') ||
        (row[field] === 'CANCELED' && 'error') ||
        (row[field] === 'PAID' && 'primary') ||
        (row[field] === 'COMPLETED' && 'success') ||
        'primary';
      return <Chip color={handleColor()} label={row[field]} />;
    }, []);

    const getComplexField = useCallback(({ row }, field) => {
      if (!field) return '';
      return field.split('.').reduce((acc, key) => (acc != null ? acc[key] : undefined), row);
    }, []);
    const getLinkedOrder = useCallback(({ row }) => {
      if (row?.order) {
        const serviceName = row.order?.service?.name;
        return serviceName ? `#${row.order.id} — ${serviceName}` : `#${row.order.id} — Custom`;
      }
      if (row?.order_id) {
        return `#${row.order_id}`;
      }
      return '';
    }, []);
    const getArrayField = useCallback(({ row }, field) => {
      return row[field].map((i) => <Chip size="small" label={i.name} variant="sucess" />);
    }, []);

    function getTransactionStatus({ row }, field) {
      return (
        <Typography
          display={'flex'}
          alignItems={'center'}
          component={'span'}
          color={+row[field] >= 0 ? 'success' : 'error'}
        >
          {+row[field] >= 0 ? (
            <ArrowDropUp fontSize="large" color="success" />
          ) : (
            <ArrowDropDown fontSize="large" color="error" />
          )}
          {separateNum(row[field])}
        </Typography>
      );
    }

    function totalPrice({ row }, field) {
      return separateNum(row[field] - row.total_discount_amount);
    }

    function getTransactionStatus({ row }, field) {
      return (
        <Typography
          display={'flex'}
          alignItems={'center'}
          component={'span'}
          color={+row[field] >= 0 ? 'success' : 'error'}
        >
          {+row[field] >= 0 ? (
            <ArrowDropUp fontSize="large" color="success" />
          ) : (
            <ArrowDropDown fontSize="large" color="error" />
          )}
          {separateNum(row[field])}
        </Typography>
      );
    }

    const getTypeIcon = useCallback(({ row }, field) => {
      if (row[field] === 'BONUS') return <CardGiftcard fontSize="large" color="primary" />;
      if (row[field] === 'ADJUSTMENT') return <EditNote fontSize="large" color="primary" />;
      if (row[field] === 'PAYMENT') return <AddCard fontSize="large" color="primary" />;
      if (row[field] === 'ORDER') return <ShoppingCart fontSize="large" color="primary" />;
      if (row[field] === 'MONEY_ORDER') return <MonetizationOn fontSize="large" color="primary" />;
      if (row[field] === 'ONLINE') return <Payment fontSize="large" color="primary" />;
      if (row[field] === 'CRYPTOCURRENCIES')
        return <CurrencyBitcoin fontSize="large" color="primary" />;
    }, []);

    const renderHtml = useCallback(
      ({ row }, field) => <div dangerouslySetInnerHTML={{ __html: row[field] }} />,
      []
    );

    const handleFunc = useCallback(
      ({ row, ...t }, name, filed) => {
        // a function renderer is a column defined by the page
        if (typeof name === 'function') return name({ row }, filed);
        switch (name) {
          case 'date':
            return handleDate({ row }, filed);
          case 'bagde':
            return handleBadge({ row }, filed);
          case 'status':
            return handleStatus({ row }, filed);
          case 'setFullName':
            return setFullName({ row }, filed);
          case 'multiBadge':
            return handleMultiBadge({ row }, filed);
          case 'progress':
            return handleProgress({ row }, filed);
          case 'progressDay':
            return handleProgressDay({ row }, filed);
          case 'orderStatus':
            return handleOrderStatus({ row }, filed);
          case 'price':
            return handlePrice({ row }, filed);
          case 'complexField':
            return getComplexField({ row }, filed);
          case 'linkedOrder':
            return getLinkedOrder({ row }, filed);
          case 'transactionStatus':
            return getTransactionStatus({ row }, filed);
          case 'typeIcon':
            return getTypeIcon({ row }, filed);
          case 'render':
            return renderHtml({ row }, filed);
          case 'total':
            return totalPrice({ row }, filed);
          case 'datalimit':
            return handleDataLimit({ row }, filed);
          case 'array':
            return getArrayField({ row }, filed);
          case 'balance':
            return handleBalance({ row }, filed);
          case 'amount':
            return handleAmount({ row }, filed);
          case 'accounts':
            return handleAccounts({ row }, filed);
          case 'user':
            return handleUser({ row }, filed);
          case 'referrer':
            return handleReferrer({ row }, filed);
          default:
            return null;
        }
      },
      [
        handleDate,
        handleBadge,
        handleStatus,
        setFullName,
        handleMultiBadge,
        handleProgress,
        handleProgressDay
      ]
    );

    const getData = useCallback(() => {
      setLoading(true);
      // Ignore responses from superseded requests (fast tab/filter switching).
      const requestId = ++requestIdRef.current;
      HttpService()
        .get(url, {
          params: {
            offset: paginateServ ? paginationModel.page * paginationModel.pageSize : null,
            limit: paginateServ ? paginationModel.pageSize : null,
            q: search?.q,
            sort: `${search.ASC ? '' : '-'}${search?.sort}`,
            ...filters
          }
        })
        .then((res) => {
          if (requestId !== requestIdRef.current) return;
          if (name) setRows(res.data[name]);
          setRowsState(res?.data?.total);
        })
        .catch((err) => {
          if (requestId !== requestIdRef.current) return;
          Http.error(err);
        })
        .finally(() => {
          if (requestId === requestIdRef.current) setLoading(false);
        });
    }, [url, paginateServ, paginationModel.page, paginationModel.pageSize, search, filters, name]);

    getDataRef.current = getData;

    // A new search/filter/tab starts from the first page.
    const isFirstRender = useRef(true);
    useEffect(() => {
      if (isFirstRender.current) {
        isFirstRender.current = false;
        return;
      }
      setPaginationModel((prev) => (prev.page === 0 ? prev : { ...prev, page: 0, offset: 0 }));
    }, [filters, search]);

    useEffect(() => {
      let active = true;

      getData();

      if (!active) {
        return;
      }

      return () => {
        active = false;
      };
    }, [getData, search]);

    const paginationServ = {
      pageSizeOptions: rowPerPage,
      rowCount: rowsState,
      loading: isLoading,
      paginationModel: paginationModel,
      paginationMode: 'server',
      onPaginationModelChange: (e) => {
        setPaginationModel({ ...e, offset: e.page * e.pageSize });
      }
    };

    const localPaginate = {
      loading: isLoading,
      initialState: {
        pagination: {
          paginationModel: { pageSize: 10, page: 0 }
        }
      }
    };

    return (
      <>
        <Menu
          ref={menuRef}
          items={
            !!moreActions &&
            (row ? moreActions.filter((i) => !i.hidden?.(row)) : moreActions).map((i) => ({
              name: i?.name,
              icon: i?.icon,
              color: i?.color,
              onClick: () => i?.onClick(row)
            }))
          }
        />

        <div style={{ height: '100%', width: '100%' }}>
          <DataGrid
            {...(paginateServ ? paginationServ : localPaginate)}
            // Grow with the rows so the page scrolls once, not a box inside the page.
            autoHeight
            // Pages hold at most 30 rows; rendering every column keeps the sticky actions cell mounted.
            disableVirtualization
            pageSizeOptions={rowPerPage}
            slots={{
              noResultsOverlay: CustomNoRowsOverlay,
              noRowsOverlay: CustomNoRowsOverlay,
              toolbar: Search
              // pagination: !paginateServ ? CustomPagination : undefined,
            }}
            slotProps={{
              toolbar: {
                setSearch,
                refresh: getData,
                showFilter,
                search,
                sortItem,
                tabsName,
                tabs,
                filters,
                setFilters,
                searchChildren
              }
            }}
            sx={style}
            columns={[
              {
                field: 'id',
                headerName: 'ID',
                width: 64,
                headerClassName: 'super-app-theme--header',
                align: 'left'
              },
              ...columns.map((item) => ({
                ...item,
                ...(item?.width ? { width: item?.width } : { flex: item?.flex ?? 1 }),
                headerClassName: 'super-app-theme--header',
                valueGetter: item?.valueGetter
                  ? (param) => handleFunc(param, item.valueGetter, item.field)
                  : null,
                renderCell: item?.renderCell
                  ? (param) => handleFunc(param, item.renderCell, item.field)
                  : null,
                valueSetter: item?.valueSetter
                  ? (param) => handleFunc(param, item.valueSetter, item.field)
                  : null
              })),
              {
                field: 'actions',
                type: 'actions',
                // Fixed to its icons: a flex column got squeezed or pushed off-screen.
                width: 16 + 40 * (rowActions.length + (moreActions ? 1 : 0)),
                headerName: '',
                headerClassName: 'super-app-theme--header',
                getActions: (params) => [
                  ...rowActions.map((item, idx) => (
                    <Tooltip key={idx} title={item.name}>
                      <GridActionsCellItem
                        disableRipple
                        icon={
                          <Icon color={item.color} size={'23px'}>
                            {item.icon}
                          </Icon>
                        }
                        onClick={() => item.onClick(params)}
                        label={item.icon}
                      />
                    </Tooltip>
                  )),

                  <GridActionsCellItem
                    onClick={(e) => {
                      menuRef.current.changeStatus(e);
                      setRow(params);
                    }}
                    sx={{
                      display: moreActions ? '' : 'none'
                    }}
                    icon={
                      <Icon color={'primary'} size={'23px'}>
                        more_vert
                      </Icon>
                    }
                    label={'Actions'}
                  />
                ]
              }
            ]}
            rows={rows.map((v, idx) => ({
              ...v,
              iid: idx + 1
            }))}
          />
        </div>
      </>
    );
  }
);
export default memo(CustomGrid);
