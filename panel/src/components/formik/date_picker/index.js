import * as React from 'react';
import { useField, useFormikContext } from 'formik';
import { MobileDatePicker } from '@mui/x-date-pickers/MobileDatePicker';
import dayjs from 'dayjs';
import { parseServerTime } from 'utils';

export default function Date({ name, options, label, slotProps, ...otherProps }) {
  const [field, mata] = useField(name);
  const { setFieldValue } = useFormikContext();

  const handleChange = (value) => {
    setFieldValue(name, value && dayjs(value).isValid() ? value : null);
  };

  const hasError = Boolean(mata && mata.touched && mata.error);
  const rawValue = field.value;
  const parsedValue =
    rawValue === null || rawValue === undefined || rawValue === ''
      ? null
      : typeof rawValue === 'string' && rawValue.includes('T')
        ? parseServerTime(rawValue)
        : dayjs(rawValue);
  const safeValue = parsedValue && parsedValue.isValid() ? parsedValue : null;

  return (
    <MobileDatePicker
      {...otherProps}
      label={label}
      value={safeValue}
      onChange={handleChange}
      slotProps={{
        ...slotProps,
        textField: {
          fullWidth: true,
          name,
          onBlur: field.onBlur,
          error: hasError,
          helperText: hasError ? mata.error : undefined,
          ...(slotProps?.textField || {})
        }
      }}
    />
  );
}
