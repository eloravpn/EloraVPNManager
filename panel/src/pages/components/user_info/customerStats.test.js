import { getOrderNetAmount, isAccountActive, summarizeCustomerContext } from './customerStats';

describe('isAccountActive', () => {
  const now = new Date('2026-06-01T00:00:00Z');

  test('returns true for enabled, unexpired account with remaining traffic', () => {
    expect(
      isAccountActive(
        {
          enable: true,
          expired_at: '2026-06-15T00:00:00Z',
          data_limit: 50 * 1024 ** 3,
          used_traffic: 10 * 1024 ** 3
        },
        now
      )
    ).toBe(true);
  });

  test('returns true for unlimited traffic and no expiry when enabled', () => {
    expect(
      isAccountActive({ enable: true, expired_at: null, data_limit: 0, used_traffic: 999 }, now)
    ).toBe(true);
  });

  test('returns false when disabled, expired, or traffic depleted', () => {
    expect(isAccountActive({ enable: false, expired_at: '2026-07-01T00:00:00Z' }, now)).toBe(false);
    expect(isAccountActive({ enable: true, expired_at: '2026-05-01T00:00:00Z' }, now)).toBe(false);
    expect(
      isAccountActive(
        {
          enable: true,
          expired_at: '2026-07-01T00:00:00Z',
          data_limit: 1000,
          used_traffic: 1000
        },
        now
      )
    ).toBe(false);
  });
});

describe('summarizeCustomerContext', () => {
  const now = new Date('2026-06-01T00:00:00Z');

  test('computes active accounts, net spent, and most recent purchase', () => {
    const user = {
      balance: 50000,
      accounts: [
        { enable: true, expired_at: '2026-07-01T00:00:00Z', data_limit: 100, used_traffic: 20 },
        { enable: false, expired_at: '2026-07-01T00:00:00Z', data_limit: 100, used_traffic: 20 },
        { enable: true, expired_at: '2026-05-01T00:00:00Z', data_limit: 100, used_traffic: 20 }
      ]
    };
    const orders = [
      {
        id: 1,
        status: 'COMPLETED',
        total: 100000,
        total_discount_amount: 10000,
        service: { name: 'Basic 30G' },
        modified_at: '2026-05-01T10:00:00Z'
      },
      {
        id: 2,
        status: 'CANCELED',
        total: 500000,
        total_discount_amount: 0,
        service: { name: 'Canceled Plan' },
        modified_at: '2026-05-25T10:00:00Z'
      },
      {
        id: 3,
        status: 'PAID',
        total: 200000,
        total_discount_amount: 25000,
        service: { name: 'Pro 60G' },
        modified_at: '2026-05-20T10:00:00Z'
      },
      // not paid for yet: neither spent nor a purchase
      { id: 4, status: 'OPEN', total: 700000, modified_at: '2026-05-30T10:00:00Z' }
    ];

    const summary = summarizeCustomerContext({ user, orders, now });
    expect(summary.totalAccounts).toBe(3);
    expect(summary.activeAccounts).toBe(1);
    expect(summary.totalOrders).toBe(4);
    expect(summary.validOrdersCount).toBe(3);
    expect(summary.totalSpent).toBe(90000 + 175000);
    expect(summary.currentBalance).toBe(50000);
    expect(summary.lastPurchase).toEqual({
      id: 3,
      serviceName: 'Pro 60G',
      netAmount: 175000,
      date: '2026-05-20T10:00:00Z',
      status: 'PAID'
    });
  });

  test('handles null user and empty orders safely', () => {
    const summary = summarizeCustomerContext({ user: null, orders: [], balance: 15000, now });
    expect(summary.totalAccounts).toBe(0);
    expect(summary.activeAccounts).toBe(0);
    expect(summary.totalOrders).toBe(0);
    expect(summary.lastPurchase).toBeNull();
    expect(summary.currentBalance).toBe(15000);
    expect(getOrderNetAmount(null)).toBe(0);
  });
});
