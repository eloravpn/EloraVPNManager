import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import MoneyReport from '.';
import Statement, { statementCsv } from './Statement';
import { periodParams, toCsv } from './periodUtils';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('components/httpService/Http', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() }
}));
jest.mock('components/formik/date_picker', () => ({ __esModule: true, default: () => null }));

const statement = {
  user_id: 7,
  name: 'Ali',
  opening: 100,
  rows: [
    {
      id: 1,
      created_at: '2026-05-01T10:00:00',
      type: 'ADJUSTMENT',
      reason: '=1+1',
      amount: -150,
      balance: -50,
      created_by: 'boss'
    }
  ],
  closing: -50,
  balance: -55,
  difference: -5
};

const report = {
  received_by_account: [
    { payment_account_id: 5, bank_name: 'Mellat', card_number: '1234', amount: 900 },
    { payment_account_id: null, amount: 100 }
  ],
  received: 1000,
  sales: -700,
  refunds: 50,
  bonuses: 20,
  adjustments: -5,
  opening: 10,
  change: 365,
  closing: 375,
  discounts: 80,
  customer_credit: 400,
  customer_debt: -25,
  without_customer: 0,
  balance_differences: [{ user_id: 7, balance: 5, transactions: 10 }]
};

const open = (path, get) => {
  HttpService.mockReturnValue({ get });
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/reports" element={<MoneyReport />} />
        <Route path="/users/:id/statement" element={<Statement />} />
      </Routes>
    </MemoryRouter>
  );
};

test('a period is whole Tehran days, and the next one starts where it ends', () => {
  const first = periodParams({ start_date: '2026-05-01', end_date: '2026-05-02' });
  const next = periodParams({ start_date: '2026-05-03', end_date: null });
  expect(first.start_date).toBe('2026-04-30T20:30:00.000Z');
  expect(first.end_date).toBe(next.start_date);
  expect(next.end_date).toBeNull();
});

test('text in the exported file cannot become a formula, and numbers stay numbers', () => {
  const [line] = toCsv([['=1+1', ' @x', '-5', '+5', 'a "b"\n=c;=d', 'علی', -5, null]])
    .slice(1)
    .split('\r\n');
  expect(line).toBe(`"'=1+1","'@x","'-5","'+5","a ""b"" =c =d","علی",-5,""`);
  expect(toCsv([])[0]).toBe('\uFEFF');
});

test('the exported statement has the opening, every row and the closing', () => {
  const [, opening, row, closing] = statementCsv(statement);
  expect(opening[5]).toBe(100);
  expect(row[0]).toBe('2026-05-01 13:30');
  expect(row.slice(1)).toEqual(['ADJUSTMENT', '=1+1', '', 150, -50, 'boss']);
  expect(closing[5]).toBe(-50);
});

test('the statement shows rows, edges and an old difference', async () => {
  const get = jest.fn().mockResolvedValue({ data: statement });
  open('/users/7/statement', get);
  expect(await screen.findByText('Opening balance')).toBeInTheDocument();
  expect(get.mock.calls[0][0]).toBe('users/7/statement');
  expect(screen.getByText('150')).toBeInTheDocument();
  expect(screen.getByText('boss')).toBeInTheDocument();
  expect(screen.getByRole('alert')).toHaveTextContent('The difference of -5 has no transaction');
});

test('the money report shows each line and links a balance that differs', async () => {
  open('/reports', jest.fn().mockResolvedValue({ data: report }));
  const row = async (name) => (await screen.findByRole('row', { name })).textContent;
  expect(await row(/^#5 Mellat/)).toContain('900');
  expect(await row(/^No bank account/)).toContain('100');
  expect(await row(/^Sales/)).toContain('-700');
  expect(await row(/^Customers owe/)).toContain('-25');
  expect(screen.getByRole('link', { name: 'Customer #7' })).toHaveAttribute(
    'href',
    '/users/7/statement'
  );
});

test('a failed request is not shown as zeros, and Show tries again', async () => {
  const get = jest.fn().mockRejectedValueOnce(new Error('no')).mockResolvedValue({ data: report });
  open('/reports', get);
  expect(await screen.findByText(/could not be loaded/)).toBeInTheDocument();
  expect(screen.queryByText('Sales')).toBeNull();
  await userEvent.click(screen.getByRole('button', { name: 'Show' }));
  await waitFor(() => expect(screen.getByText('Sales')).toBeInTheDocument());
});
