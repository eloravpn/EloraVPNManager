import * as yup from 'yup';

// Empty bonus inputs mean "no bonus": send null, not '' (the API rejects '').
export const toNullableInt = (value) =>
  value === '' || value === null || value === undefined ? null : Number(value);

// Optional whole number between 0 and max; '' is treated as empty (null).
export const optionalBonusNumber = (max) =>
  yup
    .number()
    .nullable()
    .transform((value, original) => (original === '' ? null : value))
    .integer('Must be a whole number')
    .min(0, 'Must be 0 or more')
    .max(max, `Must be at most ${max}`);
