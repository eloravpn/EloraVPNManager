import { calculateDiscounts, formatPaymentAccountLabel } from './discountUtils';

describe('calculateDiscounts', () => {
  test('returns gross total when no discounts are applied', () => {
    expect(calculateDiscounts({ grossTotal: 200000 })).toMatchObject({
      grossTotal: 200000,
      afterFixed: 200000,
      percentDiscountAmount: 0,
      totalDiscount: 0,
      finalPayable: 200000
    });
  });

  test('applies fixed order discount and percentage payment discount in order', () => {
    // 200,000 - 20,000 (service) - 30,000 (fixed) = 150,000; 10% = 15,000 -> 135,000
    expect(
      calculateDiscounts({
        grossTotal: 200000,
        serviceDiscount: 20000,
        fixedDiscount: 30000,
        discountPercent: 10
      })
    ).toMatchObject({
      afterFixed: 150000,
      percentDiscountAmount: 15000,
      totalDiscount: 65000,
      finalPayable: 135000
    });
  });

  test('clamps out-of-range discounts cleanly', () => {
    expect(
      calculateDiscounts({
        grossTotal: 100000,
        fixedDiscount: 150000,
        discountPercent: 50
      })
    ).toMatchObject({
      afterFixed: 0,
      finalPayable: 0,
      totalDiscount: 100000
    });

    expect(
      calculateDiscounts({
        grossTotal: 100000,
        fixedDiscount: -1000,
        discountPercent: 150
      })
    ).toMatchObject({
      percentDiscountAmount: 100000,
      finalPayable: 0
    });
  });
});

describe('formatPaymentAccountLabel', () => {
  test('formats bank, owner, and card number', () => {
    expect(
      formatPaymentAccountLabel({
        bank_name: 'Mellat',
        owner_name: 'Ali',
        owner_family: 'Rezaei',
        card_number: '6104337812345678'
      })
    ).toBe('Mellat - Ali Rezaei (6104337812345678)');
  });

  test('falls back cleanly when optional fields are missing', () => {
    expect(formatPaymentAccountLabel({ card_number: '6104337812345678' })).toBe('6104337812345678');
  });
});
