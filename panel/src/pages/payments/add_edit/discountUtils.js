export const calculateDiscounts = ({
  grossTotal = 0,
  serviceDiscount = 0,
  fixedDiscount = 0,
  discountPercent = 0
} = {}) => {
  const gross = Math.max(0, Number(grossTotal) || 0);
  const baseDiscount = Math.max(0, Number(serviceDiscount) || 0);
  const extraDiscount = Math.max(0, Number(fixedDiscount) || 0);
  const pct = Math.min(100, Math.max(0, Number(discountPercent) || 0));

  const afterFixed = Math.max(0, gross - baseDiscount - extraDiscount);
  const percentDiscountAmount = Math.round((afterFixed * pct) / 100);
  const finalPayable = Math.max(0, afterFixed - percentDiscountAmount);
  const totalDiscount = gross - finalPayable;

  return {
    grossTotal: gross,
    serviceDiscount: baseDiscount,
    fixedDiscount: extraDiscount,
    discountPercent: pct,
    afterFixed,
    percentDiscountAmount,
    totalDiscount,
    finalPayable
  };
};

export const formatPaymentAccountLabel = (account) => {
  if (!account) return '';
  const owner = [account.owner_name, account.owner_family].filter(Boolean).join(' ').trim();
  const bank = account.bank_name ? `${account.bank_name}` : '';
  const card = account.card_number || '';
  const prefix = [bank, owner].filter(Boolean).join(' - ');
  if (prefix && card) return `${prefix} (${card})`;
  return prefix || card;
};
