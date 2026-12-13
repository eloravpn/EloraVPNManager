import Close from '@mui/icons-material/Close';
import Person from '@mui/icons-material/Person';
import { Box, ButtonBase, FormHelperText, IconButton } from '@mui/material';
import Drawer from 'components/drawer_v2';
import { useField, useFormikContext } from 'formik';
import { memo, useEffect, useRef, useState } from 'react';
import { getFullUser } from 'services/usersService';
import UserList, { userName } from './userList';

const UserSelect = ({ name, label = 'Select User', onBlur, onChange }) => {
  const drawerRef = useRef();
  const [user, setUser] = useState(null);
  const [field, meta] = useField(name);
  const { setFieldValue } = useFormikContext();
  const hasError = Boolean(meta && meta.touched && meta.error);
  const errorId = `${name}-error`;

  // Forms use 0, '' and null for "nobody"; URL params arrive as strings.
  const value = field.value ? String(field.value) : '';
  const selected = user && String(user.id) === value ? user : null;

  // The value can be set without the picker (URL, edit form, reopened filter drawer).
  useEffect(() => {
    if (!value || selected) return undefined;
    let live = true;
    getFullUser(value)
      .then((found) => live && setUser(found))
      .catch((err) => console.log(err));
    return () => {
      live = false;
    };
  }, [value, selected]);

  const text = selected ? userName(selected) : value ? `User #${value}` : label;
  const toggle = () => drawerRef.current.onChange();

  // `picked` is the full user: callers read its accounts and balance.
  const handleSelect = (picked) => {
    // The sheet stays mounted while it slides away: a dismissed pick must not apply or reopen it.
    if (!drawerRef.current.isOpen) return;
    setFieldValue(name, picked.id);
    setUser(picked);
    toggle();
    onBlur && onBlur(picked);
    onChange && onChange(picked);
  };

  const handleClear = () => {
    setFieldValue(name, null);
    onChange && onChange(null);
  };

  return (
    <>
      <Box
        display="flex"
        alignItems="center"
        width="100%"
        my={0.5}
        sx={{
          bgcolor: 'var(--elora-subtle)',
          borderRadius: 2,
          border: '1px solid',
          borderColor: hasError ? 'error.main' : 'transparent'
        }}
      >
        <ButtonBase
          type="button"
          onClick={toggle}
          aria-haspopup="dialog"
          aria-label={value ? `${label}: ${text}` : label}
          aria-describedby={hasError ? errorId : undefined}
          sx={{
            flex: 1,
            minWidth: 0,
            minHeight: 44,
            justifyContent: 'flex-start',
            gap: 1,
            px: 1,
            borderRadius: 2,
            color: 'var(--elora-ink)',
            fontFamily: 'public-sans-bold',
            fontSize: '1.2rem',
            textAlign: 'start',
            '&.Mui-focusVisible': { outline: '2px solid var(--elora-primary)' }
          }}
        >
          <Person color={hasError ? 'error' : 'primary'} />
          {text}
        </ButtonBase>
        {value && (
          <IconButton aria-label={`Clear ${label}`} onClick={handleClear} sx={{ mx: 0.5 }}>
            <Close color="secondary" fontSize="small" />
          </IconButton>
        )}
      </Box>
      {hasError && (
        <FormHelperText id={errorId} error sx={{ mx: 1.5 }}>
          {meta.error}
        </FormHelperText>
      )}
      <Drawer ref={drawerRef} anchor="bottom">
        {/* Mounted only while the sheet is open, so nothing is fetched before that. */}
        <UserList label={label} value={value} onSelect={handleSelect} onClose={toggle} />
      </Drawer>
    </>
  );
};

export default memo(UserSelect);
