import { latinDigits } from './latinDigits';

test('digits of any keyboard give the same password', () => {
  expect(latinDigits('pass۱۲۳')).toBe('pass123');
  expect(latinDigits('pass١٢٣')).toBe('pass123');
  expect(latinDigits('رمز 9')).toBe('رمز 9');
});
