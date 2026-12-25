import { forwardRef, useCallback, useImperativeHandle, useState, useRef, useEffect } from 'react';
import List from '@mui/material/List';
import Typography from '@mui/material/Typography';
import IconButton from '@mui/material/IconButton';
import Menu from '../menu';
import useFetch from '../useFetch';
import ListLoading from '../list_loading';
import { Box, Divider, Stack } from '@mui/material';
import MoreVert from '@mui/icons-material/MoreVert';
import Card from 'components/card';
import SearchT from './Search';
import CustomNoRowsOverlay from './CustomNoRowsOverlay';
import LoadError from './LoadError';
import { menuItems, renderCell } from './cells';

const GridMobile = forwardRef((props, ref) => {
  const {
    url,
    paginateServ,
    name,
    columns,
    rowActions = [],
    moreActions = [],
    showFilter,
    sortItem,
    defaultSort,
    propsFilter,
    tabsName,
    tabs,
    searchChildren,
    noSearch,
    onRowsChange
  } = props;

  const [filters, setFilters] = useState(propsFilter);
  const [search, setSearch] = useState({
    q: null,
    sort: defaultSort ? defaultSort.value : 'expire',
    ASC: defaultSort.ASC
  });

  useImperativeHandle(ref, () => ({
    editRow(row) {
      editRow(row);
    },
    deleteRow(row) {
      deleteRow(row);
    },
    createRow(row) {
      createRow(row);
    },
    mergeFilters(partial) {
      setFilters((prev) => ({ ...(prev || {}), ...partial }));
    },
    refresh: refreshAll
  }));
  const [pageNum, setPageNum] = useState(0);

  const { isLoading, failed, data, total, editRow, deleteRow, createRow, refresh, retry, setData } =
    useFetch(url, search, pageNum, paginateServ, name, filters);

  const refreshAll = () => {
    if (!pageNum) return refresh();
    // further down only the last part would be loaded again: start from the top
    setData([]);
    setPageNum(0);
  };

  // Lets a page react to loaded rows (e.g. auto-refresh while something is sending).
  useEffect(() => {
    onRowsChange?.(data);
  }, [data, onRowsChange]);

  // A new filter/tab restarts the infinite list from the top.
  const isFirstRender = useRef(true);
  useEffect(() => {
    if (isFirstRender.current) {
      isFirstRender.current = false;
      return;
    }
    setPageNum(0);
  }, [filters]);

  const observer = useRef();
  const menuRef = useRef();

  const lastElementRef = useCallback(
    (node) => {
      if (paginateServ) {
        if (isLoading) return;
        if (observer.current) observer.current.disconnect();
        observer.current = new IntersectionObserver((entries) => {
          if (entries[0].isIntersecting && total > data.length) {
            setPageNum(data.length);
          }
        });
        if (node) observer.current.observe(node);
      }
    },
    [paginateServ, isLoading, total, data.length]
  );

  const [row, setRow] = useState(null);

  const handleClick = (event, item) => {
    setRow(item);
    menuRef.current?.changeStatus(event);
  };

  const actions = [...rowActions, ...(moreActions || [])];

  // The first column names the card; the others are its details.
  const [titleColumn, ...details] = columns.filter((col) => !col.hideOnMobile);
  const cell = (col, item) =>
    col.renderCell ? (
      renderCell(col.renderCell, item, col.field)
    ) : (
      <bdi>{item[col.field] ?? '—'}</bdi>
    );

  const list = (item) => (
    <Card
      sx={{ my: 1 }}
      sxContent={{ p: 2, '&:last-child': { pb: 2 } }}
      onClick={actions.length ? (e) => handleClick(e, item) : undefined}
    >
      <Box display="flex" alignItems="center" justifyContent="space-between" gap={1} minHeight={40}>
        <Typography component="div" fontWeight={600} color="text.primary" noWrap minWidth={0}>
          {cell(titleColumn, item)}
        </Typography>
        <Box display="flex" alignItems="center" flexShrink={0}>
          <Typography variant="caption" color="text.secondary">
            #{item.id}
          </Typography>
          {actions.length > 0 && (
            <IconButton
              aria-label={`Actions for #${item.id}`}
              aria-haspopup="menu"
              edge="end"
              onClick={(e) => {
                e.stopPropagation();
                handleClick(e, item);
              }}
              sx={{ width: 44, height: 44 }}
            >
              <MoreVert />
            </IconButton>
          )}
        </Box>
      </Box>
      <Divider sx={{ my: 1 }} />
      <Stack spacing={1}>
        {details.map((col) => (
          <Box key={col.field} display="grid" gridTemplateColumns="104px 1fr" gap={1}>
            <Typography variant="body2" color="text.secondary">
              {col.headerName}
            </Typography>
            <Typography variant="body2" component="div" noWrap minWidth={0}>
              {cell(col, item)}
            </Typography>
          </Box>
        ))}
      </Stack>
    </Card>
  );

  return (
    <Box display={'flex'} flexGrow={1} flexDirection={'column'} overflow={'hidden'} height={'100%'}>
      <Box width={'100%'} justifyContent={'space-between'} alignItems={'center'} marginY={1}>
        <SearchT
          showFilter={showFilter}
          search={search}
          sortItem={sortItem}
          refresh={refreshAll}
          tabsName={tabsName}
          tabs={tabs}
          setFilters={setFilters}
          filters={filters}
          setSearch={(v) => {
            setData([]);
            setSearch(v);
            setPageNum(0);
          }}
          searchChildren={searchChildren}
          noSearch={noSearch}
        />
        <Menu ref={menuRef} items={menuItems(actions, row && { row })} />
      </Box>
      <Box className="content">
        <List>
          {data?.map((item, idx) => (
            <div ref={lastElementRef} key={idx}>
              {list(item)}
            </div>
          ))}
        </List>
        {data.length === 0 && !isLoading && !failed && <CustomNoRowsOverlay />}
        {failed && !isLoading && <LoadError hasRows={data.length > 0} onRetry={retry} />}
        <ListLoading isLoading={isLoading} rows={data?.length > 0 && pageNum > 1 ? 5 : 15} />
      </Box>
    </Box>
  );
});
export default GridMobile;
