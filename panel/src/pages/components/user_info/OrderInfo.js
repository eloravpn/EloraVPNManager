import {
  AccountBalanceWalletOutlined,
  ExpandLess,
  ExpandMore,
  HistoryOutlined,
  ShoppingBagOutlined,
  VerifiedUserOutlined
} from '@mui/icons-material';
import {
  Box,
  Button,
  Chip,
  Collapse,
  Divider,
  Grid,
  List,
  ListItem,
  ListItemIcon,
  ListItemText,
  Paper,
  Skeleton,
  Stack,
  Typography
} from '@mui/material';
import React, { Fragment, useMemo, useState } from 'react';
import { getDayPersian, separateNum } from 'utils';
import { getOrderNetAmount, summarizeCustomerContext } from './customerStats';

const STATUS_COLORS = {
  COMPLETED: 'success',
  PAID: 'primary',
  PENDING: 'warning',
  OPEN: 'info',
  CANCELED: 'error'
};

export const OrderInfo = ({ orders = [], user = null, balance = 0, isLoading = false }) => {
  const [openInfoOrder, setOpenInfoOrder] = useState(false);

  const summary = useMemo(
    () => summarizeCustomerContext({ user, orders, balance }),
    [user, orders, balance]
  );

  const sortedOrders = useMemo(() => {
    const safeOrders = Array.isArray(orders) ? orders : [];
    return [...safeOrders].sort((a, b) => {
      const aTime = new Date(a?.modified_at || a?.created_at || 0).getTime();
      const bTime = new Date(b?.modified_at || b?.created_at || 0).getTime();
      return bTime - aTime;
    });
  }, [orders]);

  return (
    <Paper variant="outlined" sx={{ p: 1.5, mb: 1, bgcolor: 'background.default' }}>
      <Grid container spacing={1.5}>
        <Grid item xs={6} sm={3}>
          <Stack spacing={0.25}>
            <Box display="flex" alignItems="center" gap={0.5}>
              <VerifiedUserOutlined fontSize="small" color="primary" />
              <Typography variant="caption" color="text.secondary">
                Active Accounts
              </Typography>
            </Box>
            {isLoading ? (
              <Skeleton width={60} height={24} />
            ) : (
              <Typography variant="subtitle2" fontWeight={700}>
                {summary.activeAccounts} / {summary.totalAccounts}
              </Typography>
            )}
          </Stack>
        </Grid>

        <Grid item xs={6} sm={3}>
          <Stack spacing={0.25}>
            <Box display="flex" alignItems="center" gap={0.5}>
              <ShoppingBagOutlined fontSize="small" color="primary" />
              <Typography variant="caption" color="text.secondary">
                Orders
              </Typography>
            </Box>
            {isLoading ? (
              <Skeleton width={70} height={24} />
            ) : (
              <>
                <Typography variant="subtitle2" fontWeight={700}>
                  {summary.totalOrders}
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  Total: {separateNum(summary.totalSpent)}
                </Typography>
              </>
            )}
          </Stack>
        </Grid>

        <Grid item xs={6} sm={3}>
          <Stack spacing={0.25}>
            <Box display="flex" alignItems="center" gap={0.5}>
              <HistoryOutlined fontSize="small" color="primary" />
              <Typography variant="caption" color="text.secondary">
                Last Purchase
              </Typography>
            </Box>
            {isLoading ? (
              <Skeleton width={90} height={24} />
            ) : summary.lastPurchase ? (
              <>
                <Typography variant="subtitle2" fontWeight={700}>
                  {summary.lastPurchase.date ? getDayPersian(summary.lastPurchase.date) : '—'}
                </Typography>
                <Typography variant="caption" color="text.secondary" noWrap>
                  {summary.lastPurchase.serviceName} • {separateNum(summary.lastPurchase.netAmount)}
                </Typography>
              </>
            ) : (
              <Typography variant="body2" color="text.secondary">
                No purchases yet
              </Typography>
            )}
          </Stack>
        </Grid>

        <Grid item xs={6} sm={3}>
          <Stack spacing={0.25}>
            <Box display="flex" alignItems="center" gap={0.5}>
              <AccountBalanceWalletOutlined fontSize="small" color="primary" />
              <Typography variant="caption" color="text.secondary">
                Balance
              </Typography>
            </Box>
            {isLoading ? (
              <Skeleton width={70} height={24} />
            ) : (
              <Typography
                variant="subtitle2"
                fontWeight={700}
                color={summary.currentBalance < 0 ? 'error.main' : 'text.primary'}
              >
                {separateNum(summary.currentBalance)}
              </Typography>
            )}
          </Stack>
        </Grid>
      </Grid>

      <Divider sx={{ my: 1 }} />

      <Box display="flex" justifyContent="space-between" alignItems="center">
        <Typography variant="caption" color="text.secondary">
          Previous Orders ({summary.totalOrders})
        </Typography>
        <Button
          size="small"
          onClick={() => setOpenInfoOrder((prev) => !prev)}
          endIcon={openInfoOrder ? <ExpandLess /> : <ExpandMore />}
        >
          {openInfoOrder ? 'Hide History' : 'View History'}
        </Button>
      </Box>

      <Collapse in={openInfoOrder} timeout="auto" unmountOnExit>
        <Box maxHeight={180} overflow="auto" mt={1}>
          {sortedOrders.length === 0 ? (
            <Typography variant="body2" color="text.secondary" textAlign="center" py={1.5}>
              No previous orders found for this user.
            </Typography>
          ) : (
            <List dense disablePadding>
              {sortedOrders.map((order, idx) => {
                const netAmount = getOrderNetAmount(order);
                const discount = Number(order?.total_discount_amount) || 0;
                const orderDate = order?.modified_at || order?.created_at;
                return (
                  <Fragment key={order?.id || idx}>
                    <ListItem
                      disableGutters
                      secondaryAction={
                        <Chip
                          size="small"
                          label={order?.status || 'UNKNOWN'}
                          color={STATUS_COLORS[order?.status] || 'default'}
                          variant="outlined"
                        />
                      }
                    >
                      <ListItemIcon sx={{ minWidth: 32 }}>
                        <ShoppingBagOutlined fontSize="small" color="action" />
                      </ListItemIcon>
                      <ListItemText
                        primary={
                          <Typography variant="body2" fontWeight={600}>
                            #{order?.id} — {order?.service?.name || 'Custom Order'}
                          </Typography>
                        }
                        secondary={
                          <Typography variant="caption" color="text.secondary" component="span">
                            {separateNum(netAmount)}
                            {discount > 0 ? ` (Discount: -${separateNum(discount)})` : ''} •{' '}
                            {orderDate ? getDayPersian(orderDate) : '—'}
                          </Typography>
                        }
                      />
                    </ListItem>
                    {idx < sortedOrders.length - 1 && <Divider />}
                  </Fragment>
                );
              })}
            </List>
          )}
        </Box>
      </Collapse>
    </Paper>
  );
};
