import { FormControl, FormHelperText, InputLabel, MenuItem } from '@mui/material';
import { useField, useFormikContext } from 'formik';
import Loading from 'components/loading';
import SelectMD from '@mui/material/Select';

const Select = ({
  name,
  label,
  isLoading,
  options = [],
  onChange,
  labelName = 'name',
  labelName2,
  fullWidth = true,
  required,
  ...otherProps
}) => {
  const [field, mata] = useField(name);
  const { setFieldValue } = useFormikContext();
  const handleChange = (evt) => {
    const { value } = evt.target;
    const matched = options.find((i) => (i.id ?? '') === value);
    const nextValue = matched ? matched.id : value;
    setFieldValue(name, nextValue);
    onChange && onChange(matched);
  };
  const hasError = Boolean(mata && mata.touched && mata.error);
  const configSelect = {
    ...field,
    ...otherProps,
    variant: 'outlined',
    onChange: handleChange,
    value: field.value ?? ''
  };
  if (hasError) {
    configSelect.error = true;
  }
  return (
    <>
      {isLoading ? (
        <Loading size={35} />
      ) : (
        <FormControl fullWidth={fullWidth} error={hasError} required={required}>
          <InputLabel id={name}>{label}</InputLabel>
          <SelectMD labelId={name} label={label} {...configSelect}>
            {options.length > 0 &&
              Object?.keys(options)?.map((item, pos) => (
                <MenuItem key={pos} value={options[item].id ?? ''}>
                  {labelName && options[item][labelName]}
                  {labelName2 && labelName2(options[item])}
                </MenuItem>
              ))}
          </SelectMD>
          {hasError && <FormHelperText>{mata.error}</FormHelperText>}
        </FormControl>
      )}
    </>
  );
};

export default Select;
