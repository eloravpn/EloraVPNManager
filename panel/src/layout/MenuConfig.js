const groups = [
  { items: [{ title: 'Dashboard', icon: 'bar_chart', page: 'dashboard' }] },
  {
    title: 'Customers',
    items: [
      { title: 'Users', icon: 'group', page: 'users' },
      { title: 'Accounts', icon: 'manage_accounts', page: 'accounts' }
    ]
  },
  {
    title: 'Sales',
    items: [
      { title: 'Orders', icon: 'shopping_cart', page: 'orders' },
      { title: 'Payments', icon: 'payments', page: 'payments' },
      { title: 'Transactions', icon: 'paid', page: 'transactions' },
      { title: 'Money Report', icon: 'account_balance', page: 'reports' },
      { title: 'Services', icon: 'design_services', page: 'services' },
      { title: 'Discount Codes', icon: 'sell', page: 'discounts' }
    ]
  },
  {
    title: 'Messages',
    items: [
      { title: 'Notifications', icon: 'notifications', page: 'notifications' },
      { title: 'Campaigns', icon: 'campaign', page: 'campaigns' },
      { title: 'Auto Messages', icon: 'autorenew', page: 'auto-messages' }
    ]
  },
  {
    title: 'Servers',
    items: [
      { title: 'Zones', icon: 'public', page: 'zones', owner: true },
      { title: 'Hosts', icon: 'dns', page: 'hosts', owner: true },
      { title: 'Inbounds', icon: 'input', page: 'inbounds', owner: true }
    ]
  },
  {
    items: [
      { title: 'Activity Log', icon: 'history', page: 'activity', owner: true },
      { title: 'Admins', icon: 'admin_panel_settings', page: 'admins', owner: true },
      { title: 'Settings', icon: 'settings', page: 'settings', owner: true },
      { title: 'Help', icon: 'help', page: 'help' }
    ]
  }
];

const pages = groups.flatMap((group) => group.items.map((item) => item.page));

/** The menu for a role: items marked `owner` are for owners only. */
export const visibleGroups = (role) =>
  groups
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => !item.owner || role === 'owner')
    }))
    .filter(({ items }) => items.length > 0);

export const visiblePages = (role) => visibleGroups(role).flatMap(({ items }) => items);

/** The menu page a path belongs to: /orders/1 is Orders. */
export const activePage = (pathname) => {
  if (pathname === '/') return 'dashboard';
  return pages.find((page) => `${pathname}/`.startsWith(`/${page}/`));
};
