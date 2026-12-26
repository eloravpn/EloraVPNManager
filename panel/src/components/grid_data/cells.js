import {
  AddCard,
  CardGiftcard,
  CurrencyBitcoin,
  EditNote,
  MonetizationOn,
  NotInterested,
  Payment,
  ShoppingCart,
  TaskAlt
} from '@mui/icons-material';
import { Link, Stack, Typography } from '@mui/material';
import Chip from 'components/chip';
import Status from 'components/chip/Status';
import Progress from 'components/progress';
import Tooltip from 'components/tooltip';
import { enumLabel } from 'components/variables';
import { Link as RouterLink } from 'react-router-dom';
import { convertByteToInt, separateNum, timeLeft } from 'utils';
import { showMoment } from 'utils/moments';

// Cells of both grids: the desktop table and the phone cards show the same answers.

// Names may be Persian: isolated, so a number beside one does not jump into it.
const Text = ({ children, ...props }) => (
  <Typography component="span" variant="inherit" noWrap {...props}>
    {children}
  </Typography>
);

const Muted = ({ children }) => <Text color="text.secondary">{children}</Text>;

const Figure = ({ children, ...props }) => (
  <Text sx={{ fontVariantNumeric: 'tabular-nums' }} {...props}>
    {children}
  </Text>
);

const getPath = (row, path) =>
  path.split('.').reduce((value, key) => (value != null ? value[key] : undefined), row);

export const YesNo = ({ value }) =>
  value ? (
    <TaskAlt fontSize="small" color="success" titleAccess="Yes" />
  ) : (
    <NotInterested fontSize="small" color="secondary" titleAccess="No" />
  );

// Two short lines: the main value, and what belongs to it.
export const TwoLines = ({ main, sub }) => (
  <Stack minWidth={0} sx={{ lineHeight: 1.4 }}>
    <Text display="block">{main}</Text>
    {sub && (
      <Typography variant="caption" color="text.secondary" noWrap>
        {sub}
      </Typography>
    )}
  </Stack>
);

const TYPE_ICONS = {
  BONUS: CardGiftcard,
  ADJUSTMENT: EditNote,
  PAYMENT: AddCard,
  ORDER: ShoppingCart,
  MONEY_ORDER: MonetizationOn,
  ONLINE: Payment,
  CRYPTOCURRENCIES: CurrencyBitcoin
};

const chips = (items) => (items || []).map((i) => <Chip key={i.name || i} label={i.name || i} />);

const cells = {
  date: (row, field) => <Figure>{showMoment(row[field])}</Figure>,
  // Amounts carry no unit: the column heading names it.
  price: (row, field) => <Figure>{separateNum(row[field], ',', '')}</Figure>,
  total: (row, field) => (
    <Figure>{separateNum(Math.max(0, row[field] - row.total_discount_amount), ',', '')}</Figure>
  ),
  datalimit: (row, field) => <Figure>{convertByteToInt(row[field]).toFixed(2)}</Figure>,
  status: (row, field) => <YesNo value={row[field]} />,
  orderStatus: (row, field) => <Status value={row[field]} />,
  // A message has a direction of its own: a Persian one is cut at its left end.
  message: (row, field) => (
    <Text display="block" width="100%" dir="auto" textAlign="left">
      {row[field]}
    </Text>
  ),
  label: (row, field) => <Text>{enumLabel(row[field])}</Text>,
  array: (row, field) => chips(row[field]),

  complexField: (row, field) => {
    const value = getPath(row, field);
    return (
      <Text title={value == null ? undefined : String(value)}>
        <bdi>{value}</bdi>
      </Text>
    );
  },

  multiBadge: (row, field) =>
    JSON.parse(field).map((item) =>
      row[item.name] ? (
        <Tooltip key={item.name} title={item.headerName || enumLabel(item.name)}>
          <Chip label={row[item.name]} color={item.color} />
        </Tooltip>
      ) : null
    ),

  progress: (row, field) => {
    const [used, percent, limit] = JSON.parse(field);
    const usedGb = convertByteToInt(row[used]).toFixed(2);
    return (
      <Progress
        secondaryLabel={
          row[limit]
            ? `${usedGb} / ${convertByteToInt(row[limit]).toFixed(0)} GB (${(row[percent] ?? 0).toFixed(0)}%)`
            : `${usedGb} GB, unlimited`
        }
        value={row[percent]}
      />
    );
  },

  progressDay: (row) => {
    const { label, value } = timeLeft(row);
    return (
      <Tooltip
        fullWidth
        title={
          row.expired_at ? (
            <>
              {row.started_at && <div>Started {showMoment(row.started_at)}</div>}
              <div>Expires {showMoment(row.expired_at)}</div>
            </>
          ) : (
            ''
          )
        }
      >
        <Progress secondaryLabel={label} value={value} />
      </Tooltip>
    );
  },

  // Signed money: red for debt, muted for zero.
  balance: (row, field) => {
    const value = Number(row[field]) || 0;
    return (
      <Figure
        fontWeight={value < 0 ? 600 : 400}
        color={value < 0 ? 'error.main' : value > 0 ? 'text.primary' : 'text.secondary'}
      >
        {separateNum(value, ',', '')}
      </Figure>
    );
  },

  // Non-negative amount or count; zero shown muted so real values stand out.
  amount: (row, field) => {
    const value = Number(row[field]) || 0;
    return (
      <Figure color={value ? 'text.primary' : 'text.secondary'}>
        {separateNum(value, ',', '')}
      </Figure>
    );
  },

  transactionStatus: (row, field) => {
    const value = +row[field];
    return (
      <Figure fontWeight={500} color={value >= 0 ? 'success.main' : 'error.main'}>
        {value > 0 ? '+' : ''}
        {separateNum(value, ',', '')}
      </Figure>
    );
  },

  typeIcon: (row, field) => {
    const TypeIcon = TYPE_ICONS[row[field]];
    return (
      <Stack direction="row" alignItems="center" spacing={1} minWidth={0}>
        {TypeIcon && <TypeIcon fontSize="small" color="secondary" />}
        <Text>{enumLabel(row[field])}</Text>
      </Stack>
    );
  },

  // Name over its Telegram handle; the tooltip keeps every contact field reachable.
  user: (row) => {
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
        <TwoLines main={<bdi>{name || 'No name'}</bdi>} sub={handle} />
      </Tooltip>
    );
  },

  referrer: (row) =>
    row.referral_user_id ? (
      <TwoLines
        main={<bdi>{row.referrer_name || 'Unknown user'}</bdi>}
        sub={`#${row.referral_user_id}`}
      />
    ) : (
      <Muted>—</Muted>
    ),

  // "active / total" accounts, linking to the user's accounts list.
  accounts: (row) => {
    const total = Number(row.total_accounts ?? row.accounts?.length ?? 0);
    const active = Number(row.active_accounts ?? 0);
    if (!total) return <Muted>None</Muted>;
    return (
      <Tooltip title={`${active} active of ${total} accounts`}>
        <Link
          component={RouterLink}
          to={`/accounts?userId=${row.id}`}
          // the row, or on a phone its card, has a click of its own
          onClick={(e) => e.stopPropagation()}
        >
          <Figure>{`${active} / ${total}`}</Figure>
        </Link>
      </Tooltip>
    );
  },

  linkedOrder: (row) => {
    const id = row?.order?.id || row?.order_id;
    if (!id) return <Muted>—</Muted>;
    return (
      <Link
        component={RouterLink}
        to={`/orders/${id}`}
        onClick={(e) => e.stopPropagation()}
        minWidth={0}
      >
        <TwoLines main={`#${id}`} sub={row.order && (row.order.service?.name || 'Custom')} />
      </Link>
    );
  }
};

// A function renderer is a column defined by the page.
export const renderCell = (name, row, field) =>
  typeof name === 'function' ? name({ row }, field) : cells[name]?.(row, field) ?? null;

// Destructive actions close the list, whatever order the page gives them in.
export const menuItems = (actions, params) => {
  const shown = (actions || []).filter((i) => !(params && i.hidden?.(params)));
  const isRed = (i) => i.color === 'red';
  return [...shown.filter((i) => !isRed(i)), ...shown.filter(isRed)].map((i) => ({
    name: i.name,
    icon: i.icon,
    color: i.color,
    disabled: i.disabled,
    onClick: () => i.onClick(params)
  }));
};
