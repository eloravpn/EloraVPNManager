// 'MONEY_ORDER' -> 'Money order'
export const enumLabel = (value) => {
  const text = String(value ?? '')
    .toLowerCase()
    .replace(/_/g, ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
};

const options = (...ids) => ids.map((id) => ({ id, name: enumLabel(id) }));

const GLOBAL = {
  allEnableStatus: [
    { id: -1, name: 'All' },
    { id: 0, name: 'Disable' },
    { id: 1, name: 'Enable' }
  ],
  enableStatus: [
    { id: null, name: 'All' },
    { id: 1, name: 'Enable' },
    { id: 0, name: 'Disable' }
  ],
  statusColors: {
    // orders and payments
    OPEN: 'info',
    PENDING: 'warning',
    CANCELED: 'secondary',
    PAID: 'success',
    COMPLETED: 'success',
    // notifications
    pending: 'info',
    canceled: 'secondary',
    failed: 'error',
    sent: 'success'
  },
  statusOrder: options('OPEN', 'PENDING', 'CANCELED', 'PAID', 'COMPLETED'),
  statusPayment: options('PENDING', 'CANCELED', 'PAID'),
  methods: options('MONEY_ORDER', 'ONLINE', 'CRYPTOCURRENCIES'),
  type: options('PAYMENT', 'ORDER', 'BONUS', 'ADJUSTMENT'),
  statusNotifications: options('pending', 'canceled', 'failed', 'sent'),
  typeNotifications: options(
    'payment',
    'order',
    'transaction',
    'general',
    'account',
    'used_traffic',
    'expire_time'
  ),
  // completing, canceling and refunding are actions of their own
  statusOrderCreate: options('OPEN', 'PENDING', 'PAID'),
  statusOrderUnpaid: options('OPEN', 'PENDING')
};

export default GLOBAL;
