import { act, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService, { ADMIN_CHANGED } from 'components/httpService';
import { preferences } from 'utils/preferences';
import { ADMIN, refused, renderWithStore, savedToken, signIn } from 'testUtils';
import AdminGate from './AdminGate';

jest.mock('components/httpService', () => ({
  __esModule: true,
  default: jest.fn(),
  ADMIN_CHANGED: 'admin-changed'
}));

let get, post;
beforeEach(() => {
  window.appConfig = { BASE_PREFIX: 'elora' };
  signIn();
  get = jest.fn();
  post = jest.fn();
  HttpService.mockReturnValue({ get, post });
});

const show = () => renderWithStore(<AdminGate>the page</AdminGate>);

const fill = async (repeated = 'new password 1') => {
  await userEvent.type(await screen.findByLabelText('Current password'), 'temporary');
  await userEvent.type(screen.getByLabelText('New password'), 'new password 1');
  await userEvent.type(screen.getByLabelText('Repeat the new password'), repeated);
  await userEvent.click(screen.getByRole('button', { name: 'Change password' }));
};

test('no page shows before the server says who is signed in', async () => {
  let answer;
  get.mockReturnValue(new Promise((resolve) => (answer = resolve)));
  show();
  expect(screen.queryByText('the page')).toBeNull();
  expect(get).toHaveBeenCalledWith('admin/me');
  await act(async () => answer({ data: { ...ADMIN, time_zone: 'Europe/Berlin' } }));
  expect(screen.getByText('the page')).toBeInTheDocument();
  expect(preferences()).toEqual({
    time_zone: 'Europe/Berlin',
    date_format: 'jalali',
    rows_per_page: 10
  });
});

test('a failed load can be tried again', async () => {
  get.mockRejectedValueOnce(new Error('network')).mockResolvedValueOnce({ data: ADMIN });
  show();
  await userEvent.click(await screen.findByRole('button', { name: 'Try again' }));
  expect(await screen.findByText('the page')).toBeInTheDocument();
});

test('a temporary password must be changed first', async () => {
  get.mockResolvedValueOnce({ data: { ...ADMIN, must_change_password: true } });
  get.mockResolvedValueOnce({ data: ADMIN });
  post.mockResolvedValue({ data: { access_token: 'new' } });
  show();
  await fill();
  expect(await screen.findByText('the page')).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith('admin/me/password', {
    current_password: 'temporary',
    new_password: 'new password 1'
  });
  expect(savedToken()).toBe('new');
}, 20000);

test.each([
  [400, 'Your current password is wrong'],
  [429, 'Too many tries. Try again in 30 seconds.']
])(
  'a refused password (%s) shows why and keeps the login',
  async (status, detail) => {
    get.mockResolvedValue({ data: { ...ADMIN, must_change_password: true } });
    post.mockRejectedValue(refused(status, detail));
    show();
    await fill();
    expect(await screen.findByText(detail)).toBeInTheDocument();
    expect(savedToken()).toBe('old');
    expect(screen.queryByText('the page')).toBeNull();
  },
  20000
);

test('a repeated password that differs is not sent', async () => {
  get.mockResolvedValue({ data: { ...ADMIN, must_change_password: true } });
  show();
  await fill('something else');
  expect(await screen.findByText('The two passwords are not the same')).toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();
}, 20000);

test('a password reset while the panel is open asks for a new one', async () => {
  get.mockResolvedValueOnce({ data: ADMIN });
  show();
  await screen.findByText('the page');
  get.mockResolvedValueOnce({ data: { ...ADMIN, must_change_password: true } });
  act(() => {
    window.dispatchEvent(new Event(ADMIN_CHANGED));
  });
  expect(await screen.findByLabelText('Current password')).toBeInTheDocument();
  expect(screen.queryByText('the page')).toBeNull();
});

test('an answer for an older login is dropped', async () => {
  let answer;
  get.mockReturnValue(new Promise((resolve) => (answer = resolve)));
  const { store } = show();
  signIn('someone else');
  await act(async () => answer({ data: ADMIN }));
  await waitFor(() => expect(store.getState().me).toBeNull());
});
