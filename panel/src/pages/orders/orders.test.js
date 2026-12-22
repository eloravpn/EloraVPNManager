import { webcrypto } from 'crypto';
import { createRef } from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import { RefundOrder, TakePayment } from './actions';
import {
  canCompleteOrder,
  canEditOrder,
  canPayOrder,
  canRefundOrder,
  orderPrice,
  planValues
} from './rules';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('components/httpService/Http', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() }
}));
jest.mock('hooks/usePaymentAccounts', () => ({
  __esModule: true,
  default: () => ({ paymentAccounts: [], isLoading: false, getPaymentAccounts: () => {} })
}));
jest.mock('components/formik/date_picker', () => ({ __esModule: true, default: () => null }));

// jsdom has no crypto; the refund window makes its request id with it
beforeAll(() => {
  Object.defineProperty(window, 'crypto', { value: webcrypto, configurable: true });
});

const openWith = async (Action, data, row) => {
  const get = jest.fn().mockResolvedValue({ data });
  const post = jest.fn().mockResolvedValue({ data: { id: row.id } });
  HttpService.mockReturnValue({ get, post });
  const onDone = jest.fn();
  const ref = createRef();
  render(<Action ref={ref} onDone={onDone} />);
  await act(async () => ref.current.open(row));
  return { post, onDone };
};

test('each status offers only what the server accepts', () => {
  const allowed = (order) =>
    [
      ['edit', canEditOrder],
      ['pay', canPayOrder],
      ['complete', canCompleteOrder],
      ['refund', canRefundOrder]
    ]
      .filter(([, rule]) => rule({ service_id: 1, total: 100, ...order }))
      .map(([name]) => name);
  expect(allowed({ status: 'OPEN' })).toEqual(['edit', 'pay']);
  expect(allowed({ status: 'PENDING', service_id: null })).toEqual(['edit']);
  expect(allowed({ status: 'PAID' })).toEqual(['complete']);
  expect(allowed({ status: 'COMPLETED', refunded_amount: 40 })).toEqual(['refund']);
  expect(allowed({ status: 'COMPLETED', refunded_amount: 100 })).toEqual([]);
  expect(allowed({ status: 'CANCELED' })).toEqual([]);
});

test('the price counts every discount, and a debt is added to what is missing', () => {
  const order = { total: 100, total_discount_amount: '10', extra_discount: 20 };
  expect(orderPrice(order, 40)).toEqual({ price: 70, missing: 30 });
  expect(orderPrice(order, -40)).toEqual({ price: 70, missing: 110 });
  // free: the server takes it even from a customer in debt
  expect(orderPrice({ total: 100, total_discount_amount: 100 }, -40).missing).toBe(0);
});

test('picking the same plan again keeps what the order was made with', () => {
  const plan = { id: 2, price: 900, discount: 90, duration: 60, data_limit: 5 };
  const made = { duration: 30, data_limit: 3, total: 100, total_discount_amount: 10 };
  expect(planValues(plan, { id: 7, service_id: 2, ...made })).toMatchObject(made);
  const today = { duration: 60, data_limit: 5, total: 900, total_discount_amount: 90 };
  expect(planValues(plan, { id: 7, service_id: 1, ...made })).toMatchObject(today);
  expect(planValues(plan, {})).toMatchObject(today);
});

test('a customer in debt who pays all that is missing needs no debt tick', async () => {
  await openWith(TakePayment, { price: 100000, balance: -500, missing: 100500 }, { id: 9 });
  expect(await screen.findByLabelText('Received from the customer now')).toHaveValue('100,500');
  expect(screen.getByRole('button', { name: 'Mark as paid' })).toBeEnabled();
  expect(screen.queryByRole('checkbox')).toBeNull();
});

test('taking a payment starts at what is missing, and a debt must be allowed', async () => {
  const { post, onDone } = await openWith(
    TakePayment,
    { price: 100000, balance: 40000, missing: 60000 },
    { id: 7 }
  );
  const amount = await screen.findByLabelText('Received from the customer now');
  expect(amount).toHaveValue('60,000');
  const submit = screen.getByRole('button', { name: 'Mark as paid' });
  expect(submit).toBeEnabled();

  await userEvent.clear(amount);
  await userEvent.type(amount, '10000');
  expect(submit).toBeDisabled();
  await userEvent.click(screen.getByRole('checkbox'));
  await userEvent.click(submit);
  await waitFor(() => expect(onDone).toHaveBeenCalledWith({ id: 7 }));
  expect(post).toHaveBeenCalledWith(
    'orders/7/pay',
    expect.objectContaining({ price: 100000, amount: 10000, is_debt: true })
  );
});

test('a refund says what happens to the service and stays within the limit', async () => {
  const { post } = await openWith(
    RefundOrder,
    {
      change: 70000,
      balance: 0,
      recent_adjustments: [],
      account_email: 'acc10',
      turns_off: true,
      starts_order_id: 50
    },
    { id: 8 }
  );
  expect(await screen.findByText(/acc10 will be turned off.*#50 then starts/)).toBeInTheDocument();
  const amount = screen.getByLabelText('Amount to refund');
  await userEvent.type(screen.getByLabelText(/Reason/), 'too slow');
  await userEvent.clear(amount);
  await userEvent.type(amount, '70001');
  await userEvent.click(screen.getByRole('button', { name: 'Refund this order' }));
  expect(await screen.findByText(/At most .* can be refunded/)).toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();

  await userEvent.clear(amount);
  await userEvent.type(amount, '30000');
  await userEvent.click(screen.getByRole('button', { name: 'Refund this order' }));
  await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  expect(post).toHaveBeenCalledWith('orders/8/refund', {
    amount: 30000,
    reason: 'too slow',
    request_id: expect.stringMatching(/.{8,64}/)
  });
});
