import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import { verifyState } from 'pages/payments/columns';
import { ADMIN, OWNER, refused, renderWithStore, signIn } from 'testUtils';
import Admins from '.';
import { ACTIONS, activityText } from './activityText';
import { statusOf } from './columns';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.setTimeout(20000);

const PASSWORD = 'Xk7-temporary';
let get, post, put, remove;

beforeEach(() => {
  window.appConfig = { BASE_PREFIX: 'elora' };
  window.matchMedia = () => ({ matches: true, addListener() {}, removeListener() {} });
  signIn();
  get = jest.fn((url) =>
    Promise.resolve({
      data:
        url === 'admins/activity'
          ? {
              activity: [
                {
                  id: 9,
                  created_at: '2026-12-25T08:00:00',
                  actor: 'sara',
                  target: 'reza',
                  action: 'admin_disabled',
                  details: null,
                  ip: '10.0.0.7'
                }
              ],
              total: 1
            }
          : { admins: [OWNER, ADMIN], total: 2 }
    })
  );
  post = jest.fn().mockResolvedValue({ data: { admin: ADMIN, temporary_password: PASSWORD } });
  put = jest.fn().mockResolvedValue({ data: ADMIN });
  remove = jest.fn().mockResolvedValue({ data: ADMIN });
  HttpService.mockReturnValue({ get, post, put, delete: remove });
});

const show = async () => {
  renderWithStore(<Admins />, { me: OWNER });
  await screen.findByText('reza');
};
const press = (name, where = screen) =>
  userEvent.click(where.getByRole('button', { name, hidden: true }));
const openMenu = async (username) => {
  const row = screen.getByText(username).closest('[role="row"]');
  await userEvent.click(within(row).getByRole('menuitem', { name: 'Actions' }));
  return screen.findByRole('menu');
};
const choose = async (username, action) => {
  await userEvent.click(within(await openMenu(username)).getByText(action));
  return screen.findByRole('dialog');
};

test('the status that matters most is shown', () => {
  const changing = { ...ADMIN, must_change_password: true };
  expect(statusOf({ ...changing, enable: false }).label).toBe('Disabled');
  expect(statusOf(changing).label).toBe('Must change password');
  expect(statusOf(ADMIN).label).toBe('Active');
});

test('a new admin gets a temporary password that is shown once', async () => {
  await show();
  await press('Add admin');
  const dialog = await screen.findByRole('dialog');
  await userEvent.type(within(dialog).getByLabelText('Username'), 'reza');
  await userEvent.type(within(dialog).getByLabelText('Your password'), 'secret');
  await press('Add admin', within(dialog));
  expect(await screen.findByDisplayValue(PASSWORD)).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith('admins/', {
    username: 'reza',
    role: 'admin',
    full_name: '',
    email_address: '',
    phone_number: '',
    current_password: 'secret'
  });
  expect(screen.getByText(/will not be shown again/)).toBeInTheDocument();
  await press('Done');
  await waitFor(() => expect(screen.queryByDisplayValue(PASSWORD)).toBeNull());
});

test('a wrong password keeps the form and what was typed', async () => {
  post.mockRejectedValue(refused(400, 'Your current password is wrong'));
  await show();
  await press('Add admin');
  const dialog = await screen.findByRole('dialog');
  await userEvent.type(within(dialog).getByLabelText('Username'), 'reza');
  await userEvent.type(within(dialog).getByLabelText('Your password'), 'typo');
  await press('Add admin', within(dialog));
  expect(await screen.findByText('Your current password is wrong')).toBeInTheDocument();
  expect(within(dialog).getByLabelText('Username')).toHaveValue('reza');
});

test("one's own row cannot be disabled, reset or given another role", async () => {
  await show();
  const menu = await openMenu('sara');
  expect(within(menu).getByText('Edit')).toBeInTheDocument();
  expect(within(menu).queryByText('Disable')).toBeNull();
  expect(within(menu).queryByText('Reset password')).toBeNull();
  await userEvent.click(within(menu).getByText('Edit'));
  const dialog = await screen.findByRole('dialog');
  expect(within(dialog).getByLabelText('Name')).toHaveValue('Sara K.');
  expect(within(dialog).queryByLabelText('Role')).toBeNull();
});

test('a new name needs no password', async () => {
  await show();
  const dialog = await choose('reza', 'Edit');
  expect(within(dialog).queryByLabelText('Your password')).toBeNull();
  await userEvent.type(within(dialog).getByLabelText('Phone'), '0912');
  await press('Save', within(dialog));
  await waitFor(() =>
    expect(put).toHaveBeenCalledWith('admins/2', {
      full_name: 'Reza M.',
      email_address: '',
      phone_number: '0912'
    })
  );
});

test('a new role needs the password', async () => {
  await show();
  const dialog = await choose('reza', 'Edit');
  await userEvent.click(within(dialog).getByLabelText('Role'));
  await userEvent.click(await screen.findByRole('option', { name: /Owner/ }));
  await press('Save', within(dialog));
  expect(await within(dialog).findByText('Enter your password')).toBeInTheDocument();
  expect(put).not.toHaveBeenCalled();
  await userEvent.type(within(dialog).getByLabelText('Your password'), 'secret');
  await press('Save', within(dialog));
  await waitFor(() =>
    expect(put).toHaveBeenCalledWith(
      'admins/2',
      expect.objectContaining({ role: 'owner', current_password: 'secret' })
    )
  );
});

test('disabling asks first', async () => {
  await show();
  const dialog = await choose('reza', 'Disable');
  expect(put).not.toHaveBeenCalled();
  await press('Disable', within(dialog));
  await waitFor(() => expect(put).toHaveBeenCalledWith('admins/2', { enable: false }));
});

test('a reset shows the new temporary password', async () => {
  await show();
  const dialog = await choose('reza', 'Reset password');
  await userEvent.type(within(dialog).getByLabelText('Your password'), 'secret');
  await press('Reset password', within(dialog));
  expect(await screen.findByDisplayValue(PASSWORD)).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith('admins/2/reset-password', { current_password: 'secret' });
});

test('the activity tab says who did what', async () => {
  await show();
  await userEvent.click(screen.getByRole('tab', { name: 'Activity' }));
  expect(await screen.findByText('sara disabled reza')).toBeInTheDocument();
  expect(screen.getByText('10.0.0.7')).toBeInTheDocument();
});

test('every action has a sentence', () => {
  const names = `sign_in sign_in_throttled admin_created admin_edited role_changed admin_enabled
    admin_disabled password_changed password_reset signed_out_everywhere telegram_linked
    telegram_unlinked settings_changed payment_account_created payment_account_edited
    payment_account_deleted order_edited first_owner_created owner_recovered`.split(/\s+/);
  expect(Object.keys(ACTIONS).sort()).toEqual([...names].sort());
  names.forEach((action) => {
    const text = activityText({ action, actor: 'sara', target: 'reza', details: null });
    expect(text).not.toMatch(/undefined|null|_/);
  });
  expect(activityText({ action: 'moon_landing', actor: 'sara' })).toBe('sara: moon_landing');
});

test('the sentences carry what changed', () => {
  const text = (action, details, more) =>
    activityText({ action, actor: 'sara', target: null, details, ...more });
  expect(text('role_changed', { old: 'admin', new: 'owner' }, { target: 'reza' })).toBe(
    'sara changed the role of reza from admin to owner'
  );
  expect(
    text('payment_account_edited', {
      payment_account_id: 3,
      card_number: { old: '6037', new: '5022' }
    })
  ).toBe('sara edited bank account #3 (card number: 6037 to 5022)');
  expect(text('order_edited', { order_id: 8, total: { old: 5, new: null } })).toBe(
    'sara edited order #8 (total: 5 to empty)'
  );
  expect(text('settings_changed', { keys: ['TELEGRAM_API_TOKEN'] })).toBe(
    'sara changed settings: TELEGRAM_API_TOKEN'
  );
  expect(text('sign_in_throttled', null, { actor: null })).toBe(
    'Too many failed sign-ins with an unknown username'
  );
  expect(text('settings_changed', { keys: ['A'], telegram_id: 7 }, { actor: null })).toBe(
    'Telegram account 7 changed settings: A'
  );
  expect(text('admin_edited', { full_name: { old: null, new: 'S' } }, { target: 'sara' })).toBe(
    'sara edited their own details (full name: empty to S)'
  );
});

test('a payment says who approved or rejected it', () => {
  const topup = { verify: true, verified_by: null, reviewed_by: 'sara' };
  expect(verifyState({ ...topup, status: 'CANCELED' }).main).toBe('Rejected by sara');
  expect(verifyState({ ...topup, status: 'PAID' }).main).toBe('Approved by sara');
});

test('a reversed payment keeps the name of who approved it', () => {
  const reversed = { verify: true, verified_by: null, status: 'CANCELED', reversed: true };
  expect(verifyState({ ...reversed, reviewed_by: 'sara' })).toEqual({
    main: 'Approved by sara',
    sub: 'Reversed'
  });
  // nobody is saved as the one who approved it, so there is no name to show
  expect(verifyState({ ...reversed, reviewed_by: null }).main).toBe('Not confirmed');
});
