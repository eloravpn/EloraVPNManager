import { useEffect, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { Formik } from 'formik';
import { LoadingButton } from '@mui/lab';
import {
  Alert,
  Autocomplete,
  Button,
  Card,
  CardContent,
  FormControlLabel,
  Grid,
  MenuItem,
  Stack,
  Switch,
  TextField,
  Typography
} from '@mui/material';
import { MobileDateTimePicker } from '@mui/x-date-pickers';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import { getAllServices } from 'services/servicesService';
import { getOffer, saveOffer } from 'services/discountService';
import {
  coveredServices,
  emptyValues,
  generateCode,
  offerSchema,
  offerSummary,
  serverErrors,
  toFormValues,
  toPayload
} from '../discountFormat';
import { fromPickedTime, toPicked } from 'utils/moments';
import { preferences } from 'utils/preferences';

const Section = ({ title, children }) => (
  <Card sx={{ mb: 2 }}>
    <CardContent>
      <Typography variant="h6" gutterBottom>
        {title}
      </Typography>
      {children}
    </CardContent>
  </Card>
);

const CONDITIONS = [
  ['min_order_amount', 'max_order_amount', 'Order amount', 'Toman'],
  ['min_total_spent', 'max_total_spent', 'Total spent so far', 'Toman'],
  ['min_balance', 'max_balance', 'Wallet balance', 'Toman'],
  ['min_member_days', 'max_member_days', 'Days since joining', 'days']
];

const DiscountForm = () => {
  const { id } = useParams();
  const { state } = useLocation();
  const navigate = useNavigate();
  const editing = Boolean(id);
  const [services, setServices] = useState([]);
  const [initial, setInitial] = useState(editing ? null : emptyValues());
  const [formError, setFormError] = useState(null);

  useEffect(() => {
    getAllServices({})
      .then(setServices)
      .catch((err) => Http.error(err));
  }, []);

  useEffect(() => {
    if (editing) {
      getOffer(id)
        .then((offer) => setInitial(toFormValues(offer)))
        .catch((err) => Http.error(err));
    } else if (state?.from) {
      // Duplicate: same rules, a new code and a name to change.
      setInitial({
        ...toFormValues(state.from),
        name: `${state.from.name} (copy)`,
        code: ''
      });
    }
  }, [editing, id, state]);

  if (!initial) return null;

  const submit = (values, { setSubmitting, setErrors }) => {
    setFormError(null);
    saveOffer(id, toPayload(values))
      .then(() => {
        Notification.success('Saved');
        navigate('/discounts');
      })
      .catch((err) => {
        // Stay on the form with everything typed; show the reason next to it.
        const { fields, message } = serverErrors(err);
        setErrors(fields);
        setFormError(message || (Object.keys(fields).length ? null : 'Could not save the offer'));
        Http.error(err);
      })
      .finally(() => setSubmitting(false));
  };

  return (
    <Formik
      initialValues={initial}
      validationSchema={offerSchema}
      onSubmit={submit}
      enableReinitialize
    >
      {({
        values,
        errors,
        touched,
        handleChange,
        handleBlur,
        setFieldValue,
        handleSubmit,
        isSubmitting
      }) => {
        const shown = (name) => Boolean(errors[name] && touched[name]);
        const field = (name, label, extra = {}) => ({
          name,
          label,
          value: values[name] ?? '',
          onChange: handleChange,
          onBlur: handleBlur,
          error: shown(name),
          helperText: shown(name) ? errors[name] : extra.helperText,
          fullWidth: true,
          size: 'small',
          ...extra
        });
        const number = (name, label, extra = {}) =>
          field(name, label, { type: 'number', inputProps: { min: 0 }, ...extra });
        const time = (name, label) => (
          <MobileDateTimePicker
            label={label}
            value={toPicked(values[name])}
            ampm={false}
            onChange={(value) =>
              setFieldValue(name, value && value.isValid() ? fromPickedTime(value) : null)
            }
            slotProps={{
              textField: {
                fullWidth: true,
                size: 'small',
                error: shown(name),
                helperText: shown(name) ? errors[name] : `Time zone: ${preferences().time_zone}`,
                onBlur: handleBlur
              },
              actionBar: { actions: ['clear', 'cancel', 'accept'] }
            }}
          />
        );
        const chosen = services.filter((s) => values.service_ids.includes(s.id));
        const covered =
          values.discount_type === 'fixed'
            ? coveredServices(values.discount_value, values.all_services ? services : chosen)
            : [];
        const summary = offerSummary(values);

        return (
          <form onSubmit={handleSubmit} noValidate>
            <Typography variant="h4" component="h1" gutterBottom>
              {editing ? 'Edit discount' : 'New discount'}
            </Typography>
            {formError && (
              <Alert severity="error" sx={{ mb: 2 }}>
                {formError}
              </Alert>
            )}

            <Section title="Discount">
              <Grid container spacing={2}>
                <Grid item xs={12} md={6}>
                  <TextField {...field('name', 'Name')} />
                </Grid>
                <Grid item xs={12} md={6}>
                  <TextField
                    {...field('kind', 'Kind')}
                    select
                    disabled={editing}
                    helperText={
                      values.kind === 'personal'
                        ? 'One code per customer, made when a campaign sends it'
                        : 'One code for everyone'
                    }
                  >
                    <MenuItem value="shared">Shared code</MenuItem>
                    <MenuItem value="personal">Personal codes</MenuItem>
                  </TextField>
                </Grid>
                {values.kind === 'shared' && (
                  <Grid item xs={12} md={6}>
                    <TextField
                      {...field('code', 'Code')}
                      disabled={editing}
                      inputProps={{ style: { textTransform: 'uppercase' } }}
                      InputProps={{
                        endAdornment: !editing && (
                          <Button
                            size="small"
                            onClick={() => setFieldValue('code', generateCode())}
                          >
                            Generate
                          </Button>
                        )
                      }}
                    />
                  </Grid>
                )}
                <Grid item xs={6} md={3}>
                  <TextField {...field('discount_type', 'Type')} select>
                    <MenuItem value="percent">Percent</MenuItem>
                    <MenuItem value="fixed">Fixed amount</MenuItem>
                  </TextField>
                </Grid>
                <Grid item xs={6} md={3}>
                  <TextField
                    {...number(
                      'discount_value',
                      values.discount_type === 'percent' ? 'Percent' : 'Toman off'
                    )}
                  />
                </Grid>
                {values.discount_type === 'percent' && (
                  <Grid item xs={12} md={6}>
                    <TextField
                      {...number('max_discount', 'Largest discount (Toman)', {
                        helperText: 'Leave empty for no cap'
                      })}
                    />
                  </Grid>
                )}
              </Grid>
            </Section>

            <Section title="When">
              <Grid container spacing={2}>
                <Grid item xs={12} md={6}>
                  {time('starts_at', 'Starts')}
                </Grid>
                <Grid item xs={12} md={6}>
                  {time('ends_at', 'Ends')}
                </Grid>
                {values.kind === 'personal' && (
                  <Grid item xs={12} md={6}>
                    <TextField
                      {...number('valid_days', 'Each code works for (days)', {
                        helperText:
                          'Counted from the day the code is sent. Empty: until the offer ends'
                      })}
                    />
                  </Grid>
                )}
              </Grid>
            </Section>

            <Section title="Which services">
              <FormControlLabel
                control={
                  <Switch
                    checked={values.all_services}
                    onChange={(e) => setFieldValue('all_services', e.target.checked)}
                  />
                }
                label="All services"
              />
              {!values.all_services && (
                <Autocomplete
                  multiple
                  size="small"
                  options={services}
                  value={chosen}
                  getOptionLabel={(s) => s.name || `#${s.id}`}
                  isOptionEqualToValue={(a, b) => a.id === b.id}
                  onChange={(_, list) =>
                    setFieldValue(
                      'service_ids',
                      list.map((s) => s.id)
                    )
                  }
                  renderInput={(params) => (
                    <TextField
                      {...params}
                      label="Services"
                      error={Boolean(errors.service_ids)}
                      helperText={errors.service_ids}
                    />
                  )}
                />
              )}
              {covered.length > 0 && (
                <Alert severity="warning" sx={{ mt: 1 }}>
                  {`This amount covers the full price of ${covered
                    .map((s) => s.name)
                    .join(', ')}. Those would be free.`}
                </Alert>
              )}
              <FormControlLabel
                sx={{ display: 'block', mt: 1 }}
                control={
                  <Switch
                    checked={values.stacks_with_service_discount}
                    onChange={(e) =>
                      setFieldValue('stacks_with_service_discount', e.target.checked)
                    }
                  />
                }
                label="Add to the service's own discount"
              />
            </Section>

            <Section title="Who can use it">
              <FormControlLabel
                control={
                  <Switch
                    checked={values.first_purchase_only}
                    onChange={(e) => setFieldValue('first_purchase_only', e.target.checked)}
                  />
                }
                label="First purchase only"
              />
              <Grid container spacing={2} sx={{ mt: 0 }}>
                {!values.first_purchase_only && (
                  <>
                    <Grid item xs={6} md={3}>
                      <TextField {...number('min_purchases', 'Purchases so far, at least')} />
                    </Grid>
                    <Grid item xs={6} md={3}>
                      <TextField
                        {...number('max_purchases', 'Purchases so far, at most', {
                          helperText: '0 means first purchase only'
                        })}
                      />
                    </Grid>
                    <Grid item md={6} sx={{ display: { xs: 'none', md: 'block' } }} />
                  </>
                )}
                {CONDITIONS.map(([min, max, label, unit]) => (
                  <Grid item xs={12} md={6} key={min}>
                    <Stack direction="row" spacing={1}>
                      <TextField {...number(min, `${label}, at least (${unit})`)} />
                      <TextField {...number(max, `${label}, at most (${unit})`)} />
                    </Stack>
                  </Grid>
                ))}
                <Grid item xs={12}>
                  <TextField
                    {...field('channel', 'Required channel')}
                    helperText={
                      errors.channel ||
                      'Optional: the customer must be a member. @name or a t.me link of a public channel, besides the main one. The bot must be an admin there.'
                    }
                  />
                </Grid>
              </Grid>
            </Section>

            <Section title="Limits">
              <Grid container spacing={2}>
                <Grid item xs={12} md={6}>
                  <TextField
                    {...number('max_uses', 'Total uses', { helperText: 'Empty for no limit' })}
                  />
                </Grid>
                {values.kind === 'shared' && (
                  <Grid item xs={12} md={6}>
                    <TextField {...number('max_uses_per_user', 'Uses per customer')} />
                  </Grid>
                )}
              </Grid>
            </Section>

            {summary && (
              <Alert severity="info" sx={{ mb: 2 }}>
                {summary}
              </Alert>
            )}
            <Stack direction="row" spacing={1}>
              <LoadingButton type="submit" variant="contained" loading={isSubmitting}>
                {editing ? 'Save' : 'Create'}
              </LoadingButton>
              <Button onClick={() => navigate('/discounts')}>Cancel</Button>
            </Stack>
          </form>
        );
      }}
    </Formik>
  );
};

export default DiscountForm;
