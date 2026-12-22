import { separateNum } from 'utils';

const transactionText = ({ type, amount }) => {
  if (type === 'ORDER')
    return amount < 0 ? 'Charged from the balance' : 'Given back to the balance';
  if (type === 'PAYMENT') return 'Payment added to the balance';
  if (type === 'BONUS') return 'Bonus added to the balance';
  return 'Balance corrected';
};

/** Everything with a stored date, oldest first. When an order was delivered is not stored. */
export const orderHistory = ({ order, payments, transactions, code }) =>
  [
    { at: order.created_at, text: 'Order created' },
    code && { at: code.created_at, text: `Discount code ${code.code} used` },
    ...payments.map((payment) => ({
      at: payment.created_at,
      text: `Payment #${payment.id} recorded: ${separateNum(payment.total)}`
    })),
    ...transactions.map((row) => ({
      at: row.created_at,
      text: `${transactionText(row)}: ${separateNum(row.amount)}`,
      by: row.created_by
    })),
    // a canceled order never changes again
    order.status === 'CANCELED' && {
      at: order.modified_at,
      text: `Order canceled${order.cancel_reason ? `: ${order.cancel_reason}` : ''}`,
      by: order.canceled_by
    },
    code?.returned_at && { at: code.returned_at, text: `Discount code ${code.code} given back` }
  ]
    .filter(Boolean)
    // the sort keeps the order above for equal times
    .sort((a, b) => String(a.at || '').localeCompare(String(b.at || '')));
