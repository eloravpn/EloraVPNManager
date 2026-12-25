import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useLocation } from 'react-router-dom';
import HttpService from 'components/httpService';
import { ADMIN, OWNER, refused, renderWithStore, savedToken, signIn } from 'testUtils';
import AppRoutes from '.';

// ES modules, which this Jest cannot load
jest.mock('axios', () => ({}));
jest.mock('components/httpService', () => ({
  __esModule: true,
  default: jest.fn(),
  ADMIN_CHANGED: 'admin-changed'
}));
jest.mock('pages/dashboard', () => ({ __esModule: true, default: () => 'dashboard page' }));
jest.mock('pages/reports', () => ({ __esModule: true, default: () => 'reports page' }));
jest.mock('pages/settings', () => ({ __esModule: true, default: () => 'settings page' }));
jest.mock('pages/orders/details', () => ({ __esModule: true, default: () => 'order page' }));

let get, post, me;
beforeEach(() => {
  window.appConfig = { BASE_PREFIX: 'elora' };
  window.matchMedia = () => ({ matches: true, addListener() {}, removeListener() {} });
  localStorage.clear();
  me = ADMIN;
  get = jest.fn(() => Promise.resolve({ data: me }));
  post = jest.fn().mockResolvedValue({ data: { access_token: 'new' } });
  HttpService.mockReturnValue({ get, post });
});

const Address = () => <output>{useLocation().pathname}</output>;
const open = (path) =>
  renderWithStore(
    <>
      <Address />
      <AppRoutes />
    </>,
    { path }
  );
const address = () => screen.getByRole('status').textContent;

const login = async () => {
  await userEvent.type(await screen.findByLabelText('Username'), 'reza');
  await userEvent.type(screen.getByLabelText('Password'), 'secret');
  await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
};

test.each([
  ['admin', 'reports', '/reports'],
  ['admin', 'settings', '/dashboard'],
  ['owner', 'settings', '/settings'],
  ['owner', 'gone', '/dashboard']
])(
  'the first page of an %s who chose %s is %s',
  async (role, start_page, expected) => {
    signIn();
    me = { ...(role === 'owner' ? OWNER : ADMIN), start_page };
    open('/start');
    await waitFor(() => expect(address()).toBe(expected));
  },
  20000
);

test('an owner page asks the server nothing for an admin', async () => {
  signIn();
  open('/hosts');
  expect(await screen.findByText('Only owners can open this page')).toBeInTheDocument();
  expect(get.mock.calls.map(([url]) => url)).toEqual(['admin/me']);
}, 20000);

test('signing in returns to the page that was asked for', async () => {
  open('/orders/5');
  await login();
  expect(await screen.findByText('order page')).toBeInTheDocument();
  expect(address()).toBe('/orders/5');
  expect(savedToken()).toBe('new');
}, 20000);

test('signing in without asking for a page opens the first page', async () => {
  me = { ...ADMIN, start_page: 'reports' };
  open('/');
  await login();
  expect(await screen.findByText('reports page')).toBeInTheDocument();
}, 20000);

test('the login form says how long to wait after too many tries', async () => {
  post.mockRejectedValue(refused(429, 'Too many tries. Try again in 30 seconds.'));
  open('/login');
  await login();
  expect(await screen.findByText('Too many tries. Try again in 30 seconds.')).toBeInTheDocument();
}, 20000);

const chooseInAccountMenu = async (name) => {
  await userEvent.click(await screen.findByRole('button', { name: /Account menu/ }));
  await userEvent.click(await screen.findByRole('menuitem', { name }));
};

test('the account menu opens the profile', async () => {
  signIn();
  open('/dashboard');
  await chooseInAccountMenu('My profile');
  expect(address()).toBe('/profile');
}, 20000);

test('logging out forgets the admin', async () => {
  signIn();
  const { store } = open('/dashboard');
  await chooseInAccountMenu('Logout');
  expect(address()).toBe('/login');
  expect(savedToken()).toBeUndefined();
  expect(store.getState().me).toBeNull();
}, 20000);
