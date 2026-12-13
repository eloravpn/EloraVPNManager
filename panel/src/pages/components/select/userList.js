import Close from '@mui/icons-material/Close';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  IconButton,
  LinearProgress,
  List,
  ListItemAvatar,
  ListItemButton,
  ListItemText,
  Stack,
  TextField,
  Typography,
  useMediaQuery
} from '@mui/material';
import Avatar from 'components/avatar';
import SEGMENTS from 'pages/users/segments';
import { useCallback, useEffect, useRef, useState } from 'react';
import { getFullUser, lookupUsers } from 'services/usersService';
import { separateNum, stringAvatar } from 'utils';

export const PAGE_SIZE = 30;

const SORTS = [
  { id: '-modified', name: 'Recently updated' },
  { id: '-created', name: 'Newest' },
  { id: 'first_name', name: 'Name A–Z' },
  { id: '-balance', name: 'Highest balance' },
  { id: 'balance', name: 'Lowest balance' }
];

export const userName = (user) =>
  [user.first_name, user.last_name].filter(Boolean).join(' ') ||
  user.username ||
  `User #${user.id}`;

const details = (user) =>
  [
    user.telegram_username && `@${user.telegram_username}`,
    user.phone_number,
    user.username,
    `#${user.id}`
  ]
    .filter(Boolean)
    .join(' · ');

const UserList = ({ label, value, onSelect, onClose }) => {
  const [text, setText] = useState('');
  const [query, setQuery] = useState({ q: '', sort: SORTS[0].id, segment: 'all' });
  const [page, setPage] = useState({ users: [], hasMore: false, loading: true, error: false });
  const [picking, setPicking] = useState(null);
  const [pickError, setPickError] = useState(false);
  const request = useRef(0);
  const pick = useRef(0);
  const alive = useRef(true);
  // Autofocus on touch screens would cover the list with the keyboard.
  const hasMouse = useMediaQuery('(pointer: fine)', { noSsr: true });

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      const q = text.trim().replace(/^@/, '');
      setQuery((old) => (old.q === q ? old : { ...old, q }));
    }, 300);
    return () => clearTimeout(timer);
  }, [text]);

  const load = useCallback(
    (offset) => {
      // Only the latest request may write: a slow older search must not replace newer results.
      const id = ++request.current;
      setPage((old) => ({ ...old, loading: true, error: false }));
      lookupUsers({ ...query, q: query.q || undefined, offset, limit: PAGE_SIZE })
        .then((users) => {
          if (id !== request.current) return;
          setPage((old) => ({
            users: offset ? [...old.users, ...users] : users,
            hasMore: users.length === PAGE_SIZE,
            loading: false,
            error: false
          }));
        })
        .catch(() => {
          if (id !== request.current) return;
          setPage((old) => ({
            users: offset ? old.users : [],
            hasMore: offset ? old.hasMore : false,
            loading: false,
            error: true
          }));
        });
    },
    [query]
  );

  useEffect(() => {
    load(0);
  }, [load]);

  const select = (row) => {
    const id = ++pick.current;
    setPicking(row.id);
    setPickError(false);
    getFullUser(row.id)
      .then((user) => {
        if (alive.current && id === pick.current) onSelect(user);
      })
      .catch(() => {
        if (!alive.current || id !== pick.current) return;
        setPicking(null);
        setPickError(true);
      });
  };

  return (
    <Box display="flex" flexDirection="column" height="80vh">
      <Stack spacing={1} px={2} pt={1} pb={1}>
        <Box display="flex" alignItems="center" justifyContent="space-between">
          <Typography variant="h6">{label}</Typography>
          <IconButton aria-label="Close" onClick={onClose}>
            <Close />
          </IconButton>
        </Box>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
          <TextField
            fullWidth
            size="small"
            type="search"
            autoFocus={hasMouse}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Name, username, phone, account email…"
            inputProps={{ 'aria-label': 'Search users' }}
          />
          {/* Native select: an MUI menu would open behind this sheet's raised z-index. */}
          <TextField
            select
            size="small"
            label="Sort by"
            value={query.sort}
            onChange={(e) => setQuery((old) => ({ ...old, sort: e.target.value }))}
            SelectProps={{ native: true }}
            sx={{ minWidth: 180 }}
          >
            {SORTS.map((sort) => (
              <option key={sort.id} value={sort.id}>
                {sort.name}
              </option>
            ))}
          </TextField>
        </Stack>
        <Box display="flex" gap={1} overflow="auto" py={0.5}>
          {SEGMENTS.map((segment) => {
            const active = query.segment === segment.id;
            return (
              <Chip
                key={segment.id}
                label={segment.name}
                color={active ? 'primary' : 'default'}
                variant={active ? 'filled' : 'outlined'}
                aria-pressed={active}
                onClick={() => setQuery((old) => ({ ...old, segment: segment.id }))}
              />
            );
          })}
        </Box>
      </Stack>
      <Box height={4}>{page.loading && <LinearProgress aria-label="Loading users" />}</Box>
      <Box flex={1} minHeight={0} overflow="auto">
        {pickError && (
          <Alert severity="error" sx={{ mx: 2 }}>
            Could not load that user. Try selecting them again.
          </Alert>
        )}
        <List disablePadding>
          {page.users.map((user) => (
            <ListItemButton
              key={user.id}
              divider
              selected={String(user.id) === value}
              onClick={() => select(user)}
            >
              <ListItemAvatar>
                <Avatar {...stringAvatar(userName(user))} />
              </ListItemAvatar>
              <ListItemText
                primary={
                  <Box component="span" display="flex" alignItems="center" gap={1}>
                    {userName(user)}
                    {user.banned && (
                      <Chip component="span" size="small" color="error" label="Banned" />
                    )}
                    {!user.enable && <Chip component="span" size="small" label="Disabled" />}
                  </Box>
                }
                secondary={details(user)}
                secondaryTypographyProps={{ sx: { overflowWrap: 'anywhere' } }}
              />
              {picking === user.id ? (
                <CircularProgress size={20} aria-label="Loading user" />
              ) : (
                Boolean(user.balance) && (
                  <Typography
                    variant="body2"
                    color={user.balance < 0 ? 'error' : 'text.secondary'}
                    sx={{ ml: 1, whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}
                  >
                    {separateNum(user.balance)}
                  </Typography>
                )
              )}
            </ListItemButton>
          ))}
        </List>
        {page.error && (
          <Alert
            severity="error"
            sx={{ m: 2 }}
            action={
              <Button color="inherit" size="small" onClick={() => load(page.users.length)}>
                Retry
              </Button>
            }
          >
            Could not load users.
          </Alert>
        )}
        {!page.loading && !page.error && page.users.length === 0 && (
          <Typography textAlign="center" color="text.secondary" m={6}>
            No users found.{' '}
            {(query.q || query.segment !== 'all') && 'Try another search or filter.'}
          </Typography>
        )}
        {page.hasMore && !page.error && (
          <Box textAlign="center" my={1}>
            <Button disabled={page.loading} onClick={() => load(page.users.length)}>
              Load more
            </Button>
          </Box>
        )}
      </Box>
    </Box>
  );
};

export default UserList;
