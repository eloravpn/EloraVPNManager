import { createRef } from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import { CancelOrder, canCancelOrder } from '.';
import { signedAmount } from 'pages/transactions/add_edit/AddEdit';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('components/httpService/Http', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() }
}));

test('shows the balance after, needs a reason, and sends it once', async () => {
  const get = jest.fn().mockResolvedValue({
    data: { change: 100000, balance: -30000, recent_adjustments: [] }
  });
  const post = jest.fn().mockResolvedValue({ data: { id: 7, status: 'CANCELED' } });
  HttpService.mockReturnValue({ get, post });
  const onDone = jest.fn();
  const ref = createRef();
  render(<CancelOrder ref={ref} onDone={onDone} />);
  act(() => ref.current.open(7));

  expect(await screen.findByText('70,000 Toman')).toBeInTheDocument();
  expect(get).toHaveBeenCalledWith('orders/7/cancel-preview');
  const submit = screen.getByRole('button', { name: 'Cancel this order' });
  expect(submit).toBeDisabled();
  await userEvent.type(screen.getByRole('textbox'), 'no stock');
  await userEvent.click(submit);

  await waitFor(() => expect(onDone).toHaveBeenCalledWith({ id: 7, status: 'CANCELED' }));
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith('orders/7/cancel', { reason: 'no stock' });
});

test('only undelivered orders can be canceled, and a debit is negative', () => {
  expect(
    ['OPEN', 'PENDING', 'PAID', 'COMPLETED', 'CANCELED'].filter((status) =>
      canCancelOrder({ status })
    )
  ).toEqual(['OPEN', 'PENDING', 'PAID']);
  expect(canCancelOrder(null)).toBe(false);
  expect(signedAmount({ kind: 'DEBIT', amount: '500' })).toBe(-500);
  expect(signedAmount({ kind: 'CREDIT', amount: '500' })).toBe(500);
});
