import { activePage } from './MenuConfig';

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
