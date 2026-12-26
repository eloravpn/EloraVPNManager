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
import HttpService from '../httpService';
import Http from '../httpService/Http';
import Search from './Search';
import CustomNoRowsOverlay from './CustomNoRowsOverlay';
import Menu from '../menu';
import LoadError from './LoadError';
import { menuItems, renderCell } from './cells';
import Tooltip from 'components/tooltip';
import { DEFAULT_ZONE, preferences } from 'utils/preferences';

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
  '& .MuiDataGrid-cell, & .MuiDataGrid-columnHeader': { padding: '0 8px' },
  // Both lines of a two-line amount end at the same edge.
  '& .MuiDataGrid-cell--textRight': { textAlign: 'right' },
  // Row actions stay on screen when a wide table scrolls sideways.
  '& .MuiDataGrid-cell[data-field="actions"]': {
    position: 'sticky',
    right: 0,
    zIndex: 1,
    backgroundColor: 'rgb(255, 255, 255)'
  }
};
const rowPerPage = [10, 20, 30];

// Outside Tehran a time carries its zone, such as "GMT+5:30".
const ZONE_LABEL_WIDTH = 64;
const withRoomForZone = (column) => {
  if (!column.field.endsWith('_at') || preferences().time_zone === DEFAULT_ZONE) return column;
  return column.width
    ? { ...column, width: column.width + ZONE_LABEL_WIDTH }
    : { ...column, minWidth: (column.minWidth ?? 130) + ZONE_LABEL_WIDTH };
};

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
      noSearch,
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
      // Merge instead of replace, so a drawer submit keeps the active tab.
      mergeFilters(partial) {
        setFilters((prev) => ({ ...(prev || {}), ...partial }));
      },
      refresh() {
        getDataRef.current?.(true);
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
    const [failed, setFailed] = useState(false);
    const [rowsState, setRowsState] = useState(0);
    const [paginationModel, setPaginationModel] = useState({
      page: 0,
      pageSize: preferences().rows_per_page,
      offset: 0
    });

    // keepRows: a refresh of the same view; after another tab or filter the old rows are wrong
    const getData = useCallback(
      (keepRows = false) => {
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
            setFailed(false);
          })
          .catch((err) => {
            if (requestId !== requestIdRef.current) return;
            Http.error(err);
            setFailed(true);
            if (!keepRows) setRows([]);
          })
          .finally(() => {
            if (requestId === requestIdRef.current) setLoading(false);
          });
      },
      [url, paginateServ, paginationModel.page, paginationModel.pageSize, search, filters, name]
    );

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
          paginationModel: { pageSize: preferences().rows_per_page, page: 0 }
        }
      }
    };

    return (
      <>
        <Menu ref={menuRef} items={menuItems(moreActions, row)} />

        {failed && <LoadError hasRows={rows.length > 0} onRetry={() => getData(true)} />}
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
            }}
            slotProps={{
              noRowsOverlay: { failed },
              toolbar: {
                setSearch,
                refresh: () => getData(true),
                showFilter,
                search,
                sortItem,
                tabsName,
                tabs,
                filters,
                setFilters,
                searchChildren,
                noSearch
              }
            }}
            sx={style}
            columns={[
              {
                field: 'id',
                headerName: 'ID',
                width: 60,
                headerClassName: 'super-app-theme--header',
                align: 'left'
              },
              ...columns.map(withRoomForZone).map((item) => ({
                ...item,
                ...(item?.width ? { width: item?.width } : { flex: item?.flex ?? 1 }),
                headerClassName: 'super-app-theme--header',
                renderCell: item?.renderCell
                  ? ({ row }) => renderCell(item.renderCell, row, item.field)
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
