import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import { preferences } from 'utils/preferences';
import { ADMIN, refused, renderWithStore, savedToken, signIn } from 'testUtils';
import Profile from '.';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.setTimeout(20000);

let get, post, put, remove;
beforeEach(() => {
  window.appConfig = { BASE_PREFIX: 'elora' };
  signIn();
  get = jest.fn();
  post = jest.fn();
  put = jest.fn((url, values) => Promise.resolve({ data: { ...ADMIN, ...values } }));
  remove = jest.fn();
  HttpService.mockReturnValue({ get, post, put, delete: remove });
});
afterEach(() => jest.useRealTimers());

const show = async (tab, me = {}) => {
  const view = renderWithStore(<Profile />, { me: { ...ADMIN, ...me } });
  if (tab) await userEvent.click(screen.getByRole('tab', { name: tab }));
  return view;
};
const click = (name) => userEvent.click(screen.getByRole('button', { name }));

test('the profile tab sends only its own fields', async () => {
  const { store } = await show();
  await userEvent.type(screen.getByLabelText('Email'), 'reza@example.com');
  await click('Save');
  await waitFor(() =>
    expect(put).toHaveBeenCalledWith('admin/me', {
      full_name: 'Reza M.',
      email_address: 'reza@example.com',
      phone_number: ''
    })
  );
  expect(store.getState().me.email_address).toBe('reza@example.com');
});

test('preferences are saved without the profile, and used at once', async () => {
  await show('Preferences');
  await userEvent.click(screen.getByLabelText('Gregorian'));
  await userEvent.click(screen.getByLabelText('Customer messages'));
  await click('Save');
  await waitFor(() =>
    expect(put).toHaveBeenCalledWith('admin/me', {
      time_zone: 'Asia/Tehran',
      date_format: 'gregorian',
      language: 'fa',
      start_page: 'dashboard',
      rows_per_page: 10,
      alert_receipts: true,
      alert_messages: false,
      alert_system: true
    })
  );
  await waitFor(() => expect(preferences().date_format).toBe('gregorian'));
});

test('the saved zone can be chosen in a browser that cannot list zones', async () => {
  const { supportedValuesOf } = Intl;
  Intl.supportedValuesOf = undefined;
  try {
    await show('Preferences', { time_zone: 'Asia/Baku' });
    await userEvent.click(screen.getByLabelText('Time zone'));
    expect(screen.getByRole('option', { name: 'Asia/Baku' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Asia/Tehran' })).toBeInTheDocument();
  } finally {
    Intl.supportedValuesOf = supportedValuesOf;
  }
});

test('an admin cannot choose an owner page as the first page', async () => {
  await show('Preferences');
  await userEvent.click(screen.getByLabelText('First page'));
  expect(screen.getByRole('option', { name: 'Payments' })).toBeInTheDocument();
  expect(screen.queryByRole('option', { name: 'Settings' })).toBeNull();
});

test('a new password keeps this login, with the new token', async () => {
  post.mockResolvedValue({ data: { access_token: 'new' } });
  await show('Security');
  await userEvent.type(screen.getByLabelText('Current password'), 'old password');
  await userEvent.type(screen.getByLabelText('New password'), 'new password 1');
  await userEvent.type(screen.getByLabelText('Repeat the new password'), 'new password 1');
  await click('Change password');
  await waitFor(() => expect(savedToken()).toBe('new'));
  expect(screen.getByLabelText('Current password')).toHaveValue('');
});

test('signing out everywhere asks first', async () => {
  post.mockResolvedValue({ data: {} });
  await show('Security');
  await click('Sign out everywhere');
  expect(post).not.toHaveBeenCalled();
  const dialog = await screen.findByRole('dialog');
  await userEvent.click(within(dialog).getByRole('button', { name: 'Sign out everywhere' }));
  await waitFor(() => expect(savedToken()).toBeUndefined());
  expect(post).toHaveBeenCalledWith('admin/me/sign-out-everywhere');
});

test('a linked Telegram shows its name and can be unlinked', async () => {
  remove.mockResolvedValue({ data: ADMIN });
  await show('Telegram', { telegram_id: 7, telegram_username: 'reza_k' });
  expect(screen.getByText('@reza_k')).toBeInTheDocument();
  await click('Unlink');
  expect(remove).not.toHaveBeenCalled();
  await userEvent.click(
    within(await screen.findByRole('dialog')).getByRole('button', { name: 'Unlink' })
  );
  expect(await screen.findByRole('button', { name: 'Link Telegram' })).toBeInTheDocument();
  expect(remove).toHaveBeenCalledWith('admin/me/telegram-link');
});

test('without a bot, linking says why it is not possible', async () => {
  await show('Telegram', { telegram_available: false });
  expect(screen.getByText(/The Telegram bot is not set up/)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Link Telegram' })).toBeNull();
});

const LINK = 'https://t.me/elora_bot?start=link_abc';
const askForLink = async (user) => {
  await user.click(screen.getByRole('button', { name: 'Link Telegram' }));
  await user.type(await screen.findByLabelText('Your password'), 'secret');
  await user.click(screen.getByRole('button', { name: 'Create link' }));
};

test('a wrong password stays in the dialog', async () => {
  post.mockRejectedValue(refused(400, 'Your current password is wrong'));
  await show('Telegram');
  await askForLink(userEvent);
  expect(await screen.findByText('Your current password is wrong')).toBeInTheDocument();
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  expect(savedToken()).toBe('old');
});

test('a link is shown until it is used, and checked every 5 seconds', async () => {
  jest.useFakeTimers();
  const user = userEvent.setup({ advanceTimers: jest.advanceTimersByTime });
  const expires_at = new Date(Date.now() + 600000).toISOString().replace('Z', '');
  post.mockResolvedValue({ data: { url: LINK, expires_at } });
  get.mockResolvedValue({ data: ADMIN });
  renderWithStore(<Profile />, { me: { ...ADMIN, payment_bot_url: 'https://t.me/pay_bot' } });
  await user.click(screen.getByRole('tab', { name: 'Telegram' }));
  await askForLink(user);
  expect(post).toHaveBeenCalledWith('admin/me/telegram-link', { current_password: 'secret' });
  expect(await screen.findByRole('link', { name: 'Open in Telegram' })).toHaveAttribute(
    'href',
    LINK
  );
  expect(screen.getByText(/works once, until/)).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'the payment bot' })).toHaveAttribute(
    'href',
    'https://t.me/pay_bot'
  );

  await act(async () => jest.advanceTimersByTime(5000));
  expect(get).toHaveBeenCalledTimes(1);
  get.mockResolvedValue({ data: { ...ADMIN, telegram_id: 7, telegram_username: 'reza_k' } });
  await act(async () => jest.advanceTimersByTime(5000));
  expect(screen.getByText('@reza_k')).toBeInTheDocument();
  expect(screen.queryByText('Open in Telegram')).toBeNull();
  await act(async () => jest.advanceTimersByTime(20000));
  expect(get).toHaveBeenCalledTimes(2);
});

test('an unused link disappears when it expires, and the checks stop', async () => {
  jest.useFakeTimers();
  const user = userEvent.setup({ advanceTimers: jest.advanceTimersByTime });
  const expires_at = new Date(Date.now() + 12000).toISOString().replace('Z', '');
  post.mockResolvedValue({ data: { url: LINK, expires_at } });
  get.mockResolvedValue({ data: ADMIN });
  renderWithStore(<Profile />, { me: ADMIN });
  await user.click(screen.getByRole('tab', { name: 'Telegram' }));
  await askForLink(user);
  await screen.findByText('Open in Telegram');
  await act(async () => jest.advanceTimersByTime(20000));
  expect(screen.queryByText('Open in Telegram')).toBeNull();
  expect(screen.getByText(/The link has expired/)).toBeInTheDocument();
  const calls = get.mock.calls.length;
  await act(async () => jest.advanceTimersByTime(20000));
  expect(get).toHaveBeenCalledTimes(calls);
});

test('Persian letters count as one character each, as the text says', async () => {
  await show('Security');
  await userEvent.type(screen.getByLabelText('New password'), 'رمزعبورمن');
  await click('Change password');
  expect(await screen.findByText('Use at least 12 characters')).toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();
});

test('a password with Persian digits is sent as at sign-in', async () => {
  post.mockResolvedValue({ data: { access_token: 'new' } });
  await show('Security');
  await userEvent.type(screen.getByLabelText('Current password'), 'old۱۲');
  await userEvent.type(screen.getByLabelText('New password'), 'new password ۳۴');
  await userEvent.type(screen.getByLabelText('Repeat the new password'), 'new password ۳۴');
  await click('Change password');
  await waitFor(() =>
    expect(post).toHaveBeenCalledWith('admin/me/password', {
      current_password: 'old12',
      new_password: 'new password 34'
    })
  );
});
