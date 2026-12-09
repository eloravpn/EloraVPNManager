import { Box, FormHelperText, FormLabel, Typography } from '@mui/material';
import { useField, useFormikContext } from 'formik';
import { useRef } from 'react';

const SelectBadge = ({
  value,
  name,
  className,
  options,
  label,
  disabled,
  itemCheckShow,
  borderRadius,
  'aria-label': ariaLabel,
  ...otherProps
}) => {
  const [field, mata] = useField(name);
  const { setFieldValue } = useFormikContext();

  const configSelect = {
    ...field,
    py: 1.7,
    ...otherProps,
    value: mata.value || '',
    id: name,
    error: null
  };

  if (mata && mata.touched && mata.error) {
    configSelect.error = true;
    configSelect.helperText = mata.error;
    configSelect.text = mata.error;
  }

  const optionRefs = useRef([]);

  const handleSingleBadge = (item) => {
    if (!disabled) setFieldValue(name, item.id);
  };

  // Radio-group keyboard model: one tab stop for the group, arrows move and select,
  // Space/Enter select. Home/End jump to the ends.
  const selectedIndex = options?.findIndex((item) => item?.id === mata.value) ?? -1;
  const tabStop = selectedIndex >= 0 ? selectedIndex : 0;

  const handleKeyDown = (e, i) => {
    if (!options?.length) return;
    let next = null;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = (i + 1) % options.length;
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp')
      next = (i - 1 + options.length) % options.length;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = options.length - 1;
    else if (e.key === ' ' || e.key === 'Enter') {
      e.preventDefault();
      handleSingleBadge(options[i]);
      return;
    }
    if (next === null) return;
    e.preventDefault();
    handleSingleBadge(options[next]);
    optionRefs.current[next]?.focus();
  };

  return (
    <>
      <Box>
        {label && (
          <FormLabel variant="outlined" id={`${name}-label`}>
            {label}
          </FormLabel>
        )}
        <Box
          id={name}
          role="radiogroup"
          aria-labelledby={label ? `${name}-label` : undefined}
          aria-label={label ? undefined : ariaLabel || name}
          aria-disabled={disabled || undefined}
          display="flex"
          justifyContent="space-between"
          alignItems="stretch"
        >
          {options?.map((item, i) => (
            <Box
              {...configSelect}
              borderRadius={borderRadius}
              mx={0.7}
              position={'relative'}
              key={i}
              id={`${name}-${i}`}
              ref={(el) => (optionRefs.current[i] = el)}
              role="radio"
              aria-checked={mata.value === item?.id}
              aria-disabled={disabled || undefined}
              tabIndex={i === tabStop ? 0 : -1}
              onKeyDown={(e) => handleKeyDown(e, i)}
              alignItems={'center'}
              onClick={() => handleSingleBadge(item)}
              className={`badge--secondary  ${className} ${
                mata.value === item?.id
                  ? disabled
                    ? 'badge--secondary-active-disabled'
                    : 'badge--secondary-active'
                  : ''
              } ${disabled && 'disabled'}`}
            >
              <Typography variant="subtitle2" color="inherit" component={'span'}>
                {item?.name}
              </Typography>
            </Box>
          ))}
        </Box>
      </Box>
      <FormHelperText {...configSelect} id={`${name}-helper`}>
        {configSelect?.text}
      </FormHelperText>
    </>
  );
};

export default SelectBadge;
