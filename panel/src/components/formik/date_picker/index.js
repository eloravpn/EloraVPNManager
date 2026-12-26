import * as React from 'react';
import { useField, useFormikContext } from 'formik';
import { MobileDatePicker } from '@mui/x-date-pickers/MobileDatePicker';
import dayjs from 'dayjs';
import { fromPicked, toPicked } from 'utils/moments';

/**
 * Holds a moment: the picked day in the admin's zone, at the time of day it had before.
 * With `day` it holds the day itself, for filters over the days of Tehran.
 */
export default function Date({ name, options, label, slotProps, day = false, ...otherProps }) {
  const [field, mata] = useField(name);
  const { setFieldValue } = useFormikContext();

  const handleChange = (value) => {
    const picked = value && dayjs(value).isValid() ? value : null;
    setFieldValue(name, picked && !day ? fromPicked(picked, field.value) : picked);
  };

  const hasError = Boolean(mata && mata.touched && mata.error);
  const pickedDay = field.value ? dayjs(field.value) : null;
  const value = day ? (pickedDay?.isValid() ? pickedDay : null) : toPicked(field.value);
  const hint = day ? 'Tehran days' : undefined;

  return (
    <MobileDatePicker
      {...otherProps}
      label={label}
      value={value}
      onChange={handleChange}
      slotProps={{
        ...slotProps,
        textField: {
          fullWidth: true,
          name,
          onBlur: field.onBlur,
          error: hasError,
          helperText: hasError ? mata.error : hint,
          ...(slotProps?.textField || {})
        }
      }}
    />
  );
}
