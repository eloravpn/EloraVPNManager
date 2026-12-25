import { activePage, visibleGroups } from './MenuConfig';

test('every page lights up exactly its own menu item', () => {
  expect(activePage('/')).toBe('dashboard');
  expect(activePage('/orders/1')).toBe('orders');
  expect(activePage('/users/3/statement')).toBe('users');
  expect(activePage('/campaigns/new')).toBe('campaigns');
  expect(activePage('/inbounds')).toBe('inbounds');
  expect(activePage('/inbounds/configs')).toBe('inbounds/configs');
  expect(activePage('/help/how-to/a')).toBe('help');
  expect(activePage('/ordersx')).toBeUndefined();
});

const pagesOf = (role) => visibleGroups(role).flatMap(({ items }) => items.map((i) => i.page));
const OWNER_PAGES = [
  'zones',
  'hosts',
  'inbounds',
  'inbounds/configs',
  'activity',
  'admins',
  'settings'
];

test('owner pages are only in an owner’s menu', () => {
  expect(pagesOf('owner')).toEqual(expect.arrayContaining(OWNER_PAGES));
  OWNER_PAGES.forEach((page) => expect(pagesOf('admin')).not.toContain(page));
  expect(pagesOf('admin')).toEqual(expect.arrayContaining(['dashboard', 'payments', 'help']));
  // no heading without items
  expect(visibleGroups('admin').every(({ items }) => items.length > 0)).toBe(true);
});
