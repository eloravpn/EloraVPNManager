import { memo, useCallback, useEffect, useMemo, useState } from 'react';
import {
  Box,
  Divider,
  FormControl,
  Grid,
  IconButton,
  InputAdornment,
  InputLabel,
  MenuItem,
  OutlinedInput,
  Select
} from '@mui/material';
import {
  ArrowDownward,
  ArrowUpward,
  FilterList,
  Refresh,
  SearchRounded
} from '@mui/icons-material';
import debouce from 'lodash.debounce';
import Tabs from 'components/tabs';
import Tooltip from 'components/tooltip';

const sorts = [
  { id: 'expire', name: 'Expire' },
  { id: 'used-traffic-percent', name: 'Used traffic%' },
  { id: 'created', name: 'Created' },
  { id: 'modified', name: 'Modified' },
  { id: 'used-traffic', name: 'Used traffic' },
  { id: 'data-limit', name: 'Data limit' }
];

const Search = (props) => {
  const {
    setSearch,
    refresh,
    showFilter,
    search,
    sortItem = sorts,
    tabs,
    tabsName,
    filters,
    searchChildren,
    // for a list whose server side cannot search
    noSearch,
    setFilters
  } = props;

  const handleChange = useCallback(
    (name, e) => {
      setSearch((prev) => ({ ...prev, [name]: e.target.value }));
    },
    [setSearch]
  );

  const handleSort = () => {
    setSearch((prev) => ({ ...prev, ASC: !prev?.ASC }));
  };

  const debouncedResults = useMemo(() => debouce(handleChange, 500), [handleChange]);

  useEffect(() => {
    return () => {
      debouncedResults.cancel();
    };
  }, [debouncedResults]);

  // Key by tabsName, not e.target.name: a tab label with markup (e.g. a count)
  // makes the click target an inner span that has no name attribute.
  const handleChangeTabs = (e, value) => {
    setFilters((res) => ({ ...res, [tabsName]: value }));
  };

  return (
    <Grid container spacing={1}>
      {tabs && (
        <Grid item xs={12}>
          <>
            <Tabs
              name={tabsName}
              tabs={tabs}
              onChange={handleChangeTabs}
              value={filters?.[tabsName] ?? null}
            />
            <Divider />
          </>
        </Grid>
      )}
      <Grid item xs={12} display="flex" flexWrap="wrap" alignItems="center" gap={1} my={1}>
        {!noSearch && (
          <OutlinedInput
            type="search"
            name="q"
            size="small"
            placeholder="Search"
            inputProps={{ 'aria-label': 'Search' }}
            onChange={(e) => debouncedResults('q', e)}
            startAdornment={
              <InputAdornment position="start">
                <SearchRounded />
              </InputAdornment>
            }
            // on a phone it shares the first row with refresh and filter
            sx={{ flex: { xs: '1 1 160px', sm: '0 1 260px' }, ml: { md: 1.5 } }}
          />
        )}
        {sortItem.length > 0 && (
          <Box display="flex" alignItems="center" sx={{ order: { xs: 2, sm: 0 } }}>
            <FormControl>
              <InputLabel id="sort-label">Sort</InputLabel>
              <Select
                labelId="sort-label"
                id="sort"
                label="Sort"
                size="small"
                value={search.sort}
                onChange={(e) => debouncedResults('sort', e)}
              >
                {sortItem.map(({ id, name }) => (
                  <MenuItem key={id} value={id}>
                    {name}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
            <Tooltip title={search.ASC ? 'Lowest or oldest first' : 'Highest or newest first'}>
              <IconButton onClick={handleSort} aria-label="Reverse the sort order">
                {search.ASC ? <ArrowUpward /> : <ArrowDownward />}
              </IconButton>
            </Tooltip>
          </Box>
        )}
        {searchChildren && <Box sx={{ order: { xs: 3, sm: 0 } }}>{searchChildren}</Box>}
        <Box display="flex" sx={{ order: 1, ml: 'auto', mr: { md: 1 } }}>
          <Tooltip title="Refresh">
            <IconButton onClick={refresh} aria-label="Refresh">
              <Refresh />
            </IconButton>
          </Tooltip>
          {showFilter && (
            <Tooltip title="Filters">
              <IconButton onClick={showFilter} aria-label="Filters">
                <FilterList />
              </IconButton>
            </Tooltip>
          )}
        </Box>
      </Grid>
    </Grid>
  );
};

export default memo(Search);
