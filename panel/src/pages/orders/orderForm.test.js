import { createRef } from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import OrderForm from './add_edit';
import OrderDetails from './details';
import { orderHistory } from './details/history';
import { discountToBalance, orderPrice, orderRequest } from './rules';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('components/httpService/Http', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() }
}));
jest.mock('components/formik/date_picker', () => ({ __esModule: true, default: () => null }));

const plan = {
  id: 3,
  name: 'Gold',
  price: 100000,
  discount: 10000,
  duration: 30,
  data_limit: 5 * 1024 ** 3
};
const customer = { id: 7, first_name: 'Ali', balance: 0, accounts: [] };

const openForm = async (props, user = customer) => {
  const get = jest.fn((url) =>
    Promise.resolve({
      data: url.startsWith('users/')
        ? user
        : { services: [plan], orders: [], payment_accounts: [], total: 0 }
    })
  );
  const post = jest.fn().mockResolvedValue({ data: {} });
  HttpService.mockReturnValue({ get, post });
  const onDone = jest.fn();
  const ref = createRef();
  render(<OrderForm refrence={ref} onDone={onDone} {...props} />);
  await act(async () => ref.current.changeStatus());
  return { post, onDone };
};

const fill = async (label, value) => {
  const field = screen.getByLabelText(label);
  await userEvent.clear(field);
  await userEvent.type(field, value);
};

const PRICE_FIELDS = [
  'total',
  'total_discount_amount',
  'extra_discount',
  'discount_percent',
  'price'
];

test.each([
  ['Payments', { withPayment: true }, 'payments/with-order'],
  ['Users and Orders', {}, 'orders']
])('the same input costs the same from %s', async (_, props, url) => {
  const { post, onDone } = await openForm({ initial: { user_id: 7 }, ...props });
  await userEvent.click(await screen.findByText('Select Service'));
  await userEvent.click(await screen.findByText('Gold'));
  await fill('Fixed discount', '5000');
  await fill('Discount percent', '10');
  // without this the browser refuses 33.3
  expect(screen.getByLabelText('Discount percent')).toHaveAttribute('step', 'any');
  expect(screen.getByText('76,500 Toman')).toBeInTheDocument();

  await userEvent.click(screen.getByRole('button', { name: 'Create order' }));
  await waitFor(() => expect(onDone).toHaveBeenCalled());
  const [sentTo, payload] = post.mock.calls[0];
  expect(sentTo).toBe(url);
  expect(PRICE_FIELDS.map((name) => payload[name])).toEqual([100000, 10000, 5000, 10, 76500]);
  expect(payload).toMatchObject({ user_id: 7, service_id: 3, account_id: null });
});

test('a discount above the price is stopped in the form', async () => {
  const { post } = await openForm({ initial: { user_id: 7 } });
  await userEvent.click(await screen.findByText('Select Service'));
  await userEvent.click(await screen.findByText('Gold'));
  await fill('Fixed discount', '90001');
  await userEvent.click(screen.getByRole('button', { name: 'Create order' }));
  expect(await screen.findByText('The discount is larger than the price')).toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();
});

test('what is missing with and without a payment', () => {
  const order = { total: 100, extra_discount: 20, discount_percent: 50 };
  expect(orderPrice(order, 10)).toEqual({ price: 40, missing: 30 });
  const paid = { ...order, with_payment: true, payment_status: 'PAID' };
  expect(orderPrice(paid, 0).missing).toBe(0);
  // the old debt stays, and no discount on this order removes it
  expect(orderPrice(paid, -5).missing).toBe(5);
  expect(discountToBalance(paid, -5)).toBeNull();
  // a payment nobody confirmed yet is not in the balance
  expect(orderPrice({ ...paid, payment_status: 'PENDING' }, 0).missing).toBe(40);
});

test('adding to the discount leaves exactly the balance to pay', () => {
  const order = { total: 100, total_discount_amount: 10, extra_discount: 5, discount_percent: 20 };
  for (const balance of [0, 30, -50]) {
    const closed = { ...order, ...discountToBalance(order, balance) };
    expect(orderPrice(closed, balance)).toEqual({ price: Math.max(0, balance), missing: 0 });
  }
  const edited = { total: 100, total_discount_amount: 10 };
  expect(discountToBalance(edited, 30, true)).toEqual({ total_discount_amount: 70 });
});

test('a debt is allowed only while it is asked about', () => {
  const order = { total: 100, status: 'PAID', is_debt: true };
  expect(orderRequest(order, 40)[1].is_debt).toBe(true);
  expect(orderRequest(order, 100)[1].is_debt).toBe(false);
});

test('a free order records no payment, and a typed size is sent in bytes', () => {
  const free = { with_payment: true, payment_status: 'PAID', status: 'OPEN', total: 0 };
  const [url, payload] = orderRequest({ ...free, data_limit: '2' });
  expect(url).toBe('orders');
  expect(payload).toMatchObject({ status: 'OPEN', data_limit: 2 * 1024 ** 3 });
  expect(orderRequest({ ...free, total: 5 })[0]).toBe('payments/with-order');
});

const details = {
  order: {
    id: 9,
    status: 'CANCELED',
    total: 100000,
    total_discount_amount: 10000,
    paid_amount: 0,
    refunded_amount: 0,
    created_at: '2026-05-01T10:00:00',
    modified_at: '2026-05-03T10:00:00.5',
    canceled_by: 'boss',
    cancel_reason: 'asked',
    user: { id: 7, first_name: 'Ali' },
    account: null,
    service: null
  },
  payments: [
    {
      id: 4,
      total: 90000,
      status: 'PAID',
      method: 'ONLINE',
      created_at: '2026-05-01T10:00:00'
    }
  ],
  transactions: [
    { id: 1, type: 'ORDER', amount: -90000, reason: 'paid', created_at: '2026-05-01T10:00:00' },
    {
      id: 2,
      type: 'ORDER',
      amount: 90000,
      reason: '<b>asked</b>',
      created_by: 'boss',
      created_at: '2026-05-03T10:00:00.6'
    }
  ],
  code: { code: 'NEW10', amount: 10000, created_at: '2026-05-01T10:00:00', returned_at: null }
};

test('the history is in the order things happened', () => {
  expect(orderHistory(details).map((row) => row.text.split(':')[0])).toEqual([
    'Order created',
    'Discount code NEW10 used',
    'Payment #4 recorded',
    'Charged from the balance',
    'Order canceled',
    'Given back to the balance'
  ]);
});

test('the details page shows an order without a service or an account', async () => {
  const get = jest.fn().mockResolvedValue({ data: details });
  HttpService.mockReturnValue({ get });
  render(
    <MemoryRouter initialEntries={['/orders/9']}>
      <Routes>
        <Route path="orders/:id" element={<OrderDetails />} />
      </Routes>
    </MemoryRouter>
  );
  expect(await screen.findByText('Canceled')).toBeInTheDocument();
  expect(get).toHaveBeenCalledWith('orders/9/details');
  expect(screen.getByText(/NEW10 \(/)).toBeInTheDocument();
  // text, never HTML
  expect(screen.getByText('<b>asked</b>')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Statement' })).toHaveAttribute(
    'href',
    '/users/7/statement'
  );
});
