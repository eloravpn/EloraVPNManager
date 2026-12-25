import { memo, useCallback, useEffect, useState } from 'react';
import { Alert, DialogActions, Stack, TextField, Typography } from '@mui/material';
import { Form, Formik } from 'formik';
import * as yup from 'yup';
import Button from 'components/button';
import Http from 'components/httpService/Http';
import { getActivitySettings, saveActivitySettings } from 'services/activityService';

const numberError = 'Enter a whole number.';
const days = yup
  .number()
  .typeError(numberError)
  .integer(numberError)
  .required('Required.')
  .test(
    'range',
    'Must be 0, or 7 to 3650.',
    (value) => value === 0 || (value >= 7 && value <= 3650)
  );
const validationSchema = yup.object({ bot_days: days, event_days: days });

const FIELDS = [
  ['bot_days', 'Keep bot activity (days)'],
  ['event_days', 'Keep business events (days)']
];

const ActivityLog = () => {
  const [initialValues, setInitialValues] = useState(null);
  const [loadError, setLoadError] = useState(false);

  const load = useCallback(() => {
    setLoadError(false);
    getActivitySettings()
      .then(setInitialValues)
      .catch(() => setLoadError(true));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (loadError) {
    return (
      <Alert
        severity="error"
        action={
          <Button variant="text" size="small" color="inherit" onClick={load}>
            Retry
          </Button>
        }
      >
        Could not load the activity log settings.
      </Alert>
    );
  }
  if (!initialValues) return <Typography>Loading settings…</Typography>;

  return (
    <Formik
      initialValues={initialValues}
      validationSchema={validationSchema}
      onSubmit={(values, { resetForm, setStatus, setSubmitting }) => {
        setStatus(null);
        saveActivitySettings({
          bot_days: Number(values.bot_days),
          event_days: Number(values.event_days)
        })
          .then((saved) => {
            Http.success();
            resetForm({ values: saved });
          })
          .catch((err) => {
            Http.error(err);
            setStatus('The settings were not saved. Try again.');
          })
          .finally(() => setSubmitting(false));
      }}
    >
      {({ values, errors, touched, status, handleChange, handleBlur, isSubmitting }) => (
        <Form noValidate>
          <Stack spacing={3}>
            <Typography color="text.secondary">
              Older entries are deleted every night at 03:30, Tehran time. Deleted entries cannot be
              restored.
            </Typography>
            {FIELDS.map(([name, label]) => {
              const error = touched[name] && errors[name];
              return (
                <TextField
                  key={name}
                  id={name}
                  name={name}
                  label={label}
                  type="number"
                  inputProps={{ min: 0, max: 3650, step: 1 }}
                  value={values[name]}
                  onChange={handleChange}
                  onBlur={handleBlur}
                  error={Boolean(error)}
                  helperText={error || '0 keeps them forever. Otherwise 7 to 3650.'}
                  fullWidth
                />
              );
            })}
            {status && <Alert severity="error">{status}</Alert>}
          </Stack>
          <DialogActions>
            <Button type="submit" variant="outlined" isLoading={isSubmitting} color="primary">
              Save
            </Button>
          </DialogActions>
        </Form>
      )}
    </Formik>
  );
};

export default memo(ActivityLog);
