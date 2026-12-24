import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import Notification from 'components/toast';
import { MemoryRouter } from 'react-router-dom';
import Payments, { toParams } from '.';
import { verifyState, waitsForApproval } from './columns';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('components/httpService/Http', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() }
}));
jest.mock('components/toast', () => ({ __esModule: true, default: { success: jest.fn() } }));
jest.mock('components/formik/date_picker', () => ({ __esModule: true, default: () => null }));
jest.mock('pages/orders/add_edit', () => ({ __esModule: true, default: () => null }));

const TOPUP = {
  id: 5,
  status: 'PENDING',
  method: 'MONEY_ORDER',
  total: 0,
  submitted_amount: 500000,
  verify: true,
  verified_by: null
};

test('cleared filters are sent as null, and the tab is not a filter of the drawer', () => {
  const params = toParams({ method: 'ONLINE', verify: '', user_id: null });
  expect(params).toEqual({
    method: 'ONLINE',
    verify: null,
    payment_account_id: null,
    user_id: null,
    start_date: null,
    end_date: null
  });
});

test('a bot top-up nobody looked at is not shown as verified or as 0', () => {
  expect(verifyState(TOPUP).main).toBe('Not confirmed');
  expect(verifyState({ ...TOPUP, status: 'PAID' }).main).toBe('Verified');
  // rejected: verify stays on in the database, but nobody confirmed the money
  expect(verifyState({ ...TOPUP, status: 'CANCELED' }).main).toBe('Not confirmed');
  expect(verifyState({ ...TOPUP, verify: false }).main).toBe('Unverified');
  expect(waitsForApproval(TOPUP)).toBe(true);
  expect(waitsForApproval({ ...TOPUP, status: 'PAID', total: 400000 })).toBe(false);
});

test('an applied filter stays applied until it is cleared', async () => {
  window.matchMedia = () => ({ matches: true, addListener() {}, removeListener() {} });
  const get = jest
    .fn()
    .mockResolvedValue({ data: { payments: [], payment_accounts: [], total: 0 } });
  HttpService.mockReturnValue({ get });
  const last = () => get.mock.calls.filter(([url]) => url === 'payments').pop()[1].params;
  render(
    <MemoryRouter initialEntries={['/payments?userId=7&status=PENDING']}>
      <Payments />
    </MemoryRouter>
  );
  await userEvent.click(await screen.findByRole('button', { name: 'Filters' }));
  await userEvent.click(screen.getByRole('combobox', { name: /Verification/ }));
  await userEvent.click(await screen.findByRole('option', { name: 'Unverified' }));
  await userEvent.click(screen.getByRole('button', { name: 'Apply filters' }));

  await waitFor(() =>
    expect(last()).toMatchObject({ verify: 'false', user_id: 7, status: 'PENDING' })
  );
  await userEvent.click(await screen.findByText('Clear filters'));
  await waitFor(() => expect(last().verify ?? null).toBeNull());
  expect(last().user_id ?? null).toBeNull();
  expect(last().status).toBe('PENDING');
}, 20000);

test.each([
  ['Mark verified', TOPUP, true],
  ['Remove verification', { ...TOPUP, status: 'PAID', verified_by: 'admin' }, false]
])(
  '%s asks before it saves',
  async (action, row, verify) => {
    window.matchMedia = () => ({ matches: true, addListener() {}, removeListener() {} });
    // another admin was first: the server keeps that name
    const saved = { ...row, verified_by: verify ? 'ann' : null };
    const patch = jest.fn().mockResolvedValue({ data: saved });
    const get = jest.fn(() =>
      Promise.resolve({ data: { payments: [row], payment_accounts: [], total: 1 } })
    );
    HttpService.mockReturnValue({ get, patch });
    render(
      <MemoryRouter>
        <Payments />
      </MemoryRouter>
    );
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Actions' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: action }));
    const confirm = await screen.findByRole('button', { name: action });
    expect(patch).not.toHaveBeenCalled();
    await act(async () => userEvent.click(confirm));
    await waitFor(() => expect(patch).toHaveBeenCalledWith('payments/5/verify', { verify }));
    if (verify)
      await waitFor(() => expect(Notification.success).toHaveBeenCalledWith('Verified by ann'));
  },
  20000
);
