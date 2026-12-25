import { Alert, Box, DialogActions, Grid, Typography } from '@mui/material';
import Button from 'components/button';
import Autocomplete from 'components/formik/autocomplete';
import CheckBox from 'components/formik/checkbox';
import DatePicker from 'components/formik/date_picker';
import Select from 'components/formik/select';
import TextField from 'components/formik/textfield';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import GLOBAL from 'components/variables';
import { Form, Formik } from 'formik';
import useOrders from 'hooks/useOrders';
import usePaymentAccounts from 'hooks/usePaymentAccounts';
import useUsers from 'hooks/useUsers';
import DataLimit from 'pages/components/dataLimit';
import Durations from 'pages/components/durations';
import ServicesSelect from 'pages/components/select/services';
import UserSelect from 'pages/components/select/users';
import UserInfo from 'pages/components/user_info';
import { OrderInfo } from 'pages/components/user_info/OrderInfo';
import PriceSummary from 'pages/payments/add_edit/PriceSummary';
import { formatPaymentAccountLabel } from 'pages/payments/add_edit/discountUtils';
import { memo, useEffect, useMemo, useState } from 'react';
import { convertByteToInt, convertToByte, separateNum } from 'utils';
import { showMoment } from 'utils/moments';
import * as yup from 'yup';
import { discountToBalance, orderPrice, orderRequest, planValues, priceOf } from '../rules';

const initialForm = {
  user_id: null,
  account_id: null,
  service_id: null,
  duration: 30,
  data_limit: 0,
  ip_limit: 0,
  total: 0,
  total_discount_amount: 0,
  extra_discount: 0,
  discount_percent: 0,
  status: 'PAID',
  is_debt: false,
  payment_account_id: null,
  method: 'MONEY_ORDER',
  payment_status: 'PAID',
  verify: true
};

const money = (label) =>
  yup.number().typeError(`${label} must be a number`).min(0, `${label} cannot be negative`);

const validationSchema = yup.object({
  user_id: yup.number().nullable().required('Please select a user'),
  service_id: yup
    .number()
    .nullable()
    // an order without a service is never delivered
    .when('status', {
      is: 'PAID',
      then: (schema) => schema.required('Choose a service: an order without one cannot be paid')
    }),
  total: money('The price'),
  extra_discount: money('Discount').test(
    'fits',
    'The discount is larger than the price',
    (value, { parent }) => {
      const { grossTotal, serviceDiscount } = priceOf(parent);
      return (value || 0) <= grossTotal - serviceDiscount;
    }
  ),
  discount_percent: yup
    .number()
    .typeError('Percentage must be a number')
    .min(0, 'Must be between 0 and 100')
    .max(100, 'Must be between 0 and 100')
});

const accountLabel = ({ id, email, used_traffic, data_limit, expired_at }) =>
  `#${id} | ${email} | ${convertByteToInt(used_traffic).toFixed(1)}/${convertByteToInt(
    data_limit
  ).toFixed(1)} GB | ${expired_at ? `until ${showMoment(expired_at)}` : 'no end date'}`;

/**
 * The one form for an order: a row with an `id` is edited, anything else is a new order,
 * for `initial.user_id` when given. `onDone` is called after saving.
 */
const AddEdit = ({ refrence, initial, onDone, withPayment = false }) => {
  const isEdit = Boolean(initial?.id);
  const { getUser, user, setUser, isLoading: isLoadingUser } = useUsers();
  const { orders, isLoading: isLoadingOrders, getOrders } = useOrders();
  const {
    paymentAccounts,
    isLoading: isLoadingAccounts,
    getPaymentAccounts
  } = usePaymentAccounts();
  const [isSaving, setIsSaving] = useState(false);
  const balance = user ? user.balance || 0 : 0;

  useEffect(() => {
    if (initial?.user_id) {
      getUser(initial.user_id);
      getOrders({ user_id: initial.user_id, sort: '-modified' });
    }
    if (!isEdit) getPaymentAccounts();
  }, []);

  const initialValues = useMemo(
    () => ({
      ...initialForm,
      paid_at: new Date(),
      with_payment: withPayment && !isEdit,
      ...initial,
      ...(isEdit && {
        data_limit: initial.service_id
          ? initial.data_limit
          : convertByteToInt(initial.data_limit || 0)
      })
    }),
    []
  );

  const save = (values) => {
    if (!isEdit) return HttpService().post(...orderRequest(values, balance));
    return HttpService().put(`${api.orders}/${initial.id}`, {
      status: values.status,
      account_id: values.account_id,
      service_id: values.service_id || null,
      duration: values.duration,
      ip_limit: values.ip_limit,
      total: values.total,
      total_discount_amount: values.total_discount_amount || 0,
      data_limit: values.service_id ? values.data_limit : convertToByte(values.data_limit || 0)
    });
  };

  const handleSubmit = (values) => {
    setIsSaving(true);
    save(values)
      .then((res) => {
        Http.success(res);
        refrence.current.changeStatus();
        onDone(res.data);
      })
      .catch((err) => Http.error(err))
      .finally(() => setIsSaving(false));
  };

  return (
    <Formik
      initialValues={initialValues}
      validationSchema={validationSchema}
      onSubmit={handleSubmit}
    >
      {({ values, setValues, setFieldValue }) => {
        const { missing } = orderPrice(values, balance);
        const closing = discountToBalance(values, balance, isEdit);
        const setSome = (some) => setValues({ ...values, ...some });
        return (
          <Form>
            {user && <UserInfo user={user} isLoading={isLoadingUser} showAccount={false} />}
            <Grid container spacing={2}>
              {!isEdit && (
                <Grid item xs={12}>
                  <UserSelect
                    name="user_id"
                    label="Select User"
                    onChange={(picked) => {
                      setUser(picked || false);
                      setFieldValue('account_id', null);
                      if (picked) getOrders({ user_id: picked.id, sort: '-modified' });
                    }}
                  />
                </Grid>
              )}
              {user && (
                <Grid item xs={12}>
                  <OrderInfo
                    orders={orders}
                    user={user}
                    balance={balance}
                    isLoading={isLoadingOrders}
                  />
                </Grid>
              )}

              <Grid item xs={12}>
                <ServicesSelect
                  name="service_id"
                  onChange={(service) =>
                    setSome({ service_id: service.id, ...planValues(service, initial) })
                  }
                  onClear={() =>
                    setSome({
                      service_id: null,
                      duration: 30,
                      data_limit: 0,
                      total: 0,
                      total_discount_amount: 0,
                      extra_discount: 0,
                      discount_percent: 0
                    })
                  }
                />
              </Grid>
              {values.service_id ? (
                <Grid item xs={12}>
                  <Typography variant="body2" color="text.secondary">
                    {values.duration} days, {convertByteToInt(values.data_limit).toFixed(1)} GB
                  </Typography>
                </Grid>
              ) : (
                <>
                  <Grid item xs={12} sm={6}>
                    <TextField label="Price" price name="total" />
                  </Grid>
                  <Grid item xs={6} sm={3}>
                    <TextField label="Days" type="number" name="duration" />
                  </Grid>
                  <Grid item xs={6} sm={3}>
                    <TextField label="IP limit" type="number" name="ip_limit" />
                  </Grid>
                  <Grid item xs={12}>
                    <Durations name="duration" />
                  </Grid>
                  <Grid item xs={12}>
                    <DataLimit />
                  </Grid>
                </>
              )}
              {!isEdit && (
                <Grid item xs={12}>
                  <Autocomplete
                    label="Account to renew (empty for a new one)"
                    name="account_id"
                    options={user?.accounts || []}
                    getOptionLabel={accountLabel}
                    disabled={!values.user_id}
                  />
                </Grid>
              )}

              {isEdit ? (
                <Grid item xs={12}>
                  <TextField label="Discount" price name="total_discount_amount" />
                </Grid>
              ) : (
                <>
                  <Grid item xs={12} sm={7}>
                    <TextField label="Fixed discount" price name="extra_discount" />
                  </Grid>
                  <Grid item xs={12} sm={5}>
                    <TextField
                      label="Discount percent"
                      helperText="Of what is left after the fixed one"
                      type="number"
                      name="discount_percent"
                      inputProps={{ step: 'any' }}
                    />
                  </Grid>
                </>
              )}
              <Grid item xs={12}>
                {/* a saved order has one discount, whatever it was made of */}
                <PriceSummary
                  breakdown={priceOf(
                    isEdit
                      ? { total: values.total, extra_discount: values.total_discount_amount }
                      : values
                  )}
                />
              </Grid>

              <Grid item xs={12}>
                <Select
                  label="Order status"
                  name="status"
                  options={isEdit ? GLOBAL.statusOrderUnpaid : GLOBAL.statusOrderCreate}
                />
              </Grid>
              {isEdit ? (
                <Grid item xs={12}>
                  <Alert severity="info">
                    Saving takes no money. Use &quot;Take payment&quot; in the list to pay it.
                  </Alert>
                </Grid>
              ) : (
                <Grid item xs={12}>
                  <CheckBox name="with_payment" label="Record a payment of this price now" />
                  {!values.with_payment && values.status === 'PAID' && (
                    <Typography variant="body2" color="text.secondary">
                      The price is taken from the balance.
                    </Typography>
                  )}
                </Grid>
              )}
              {values.with_payment && (
                <>
                  <Grid item xs={12}>
                    <Autocomplete
                      label="Payment Account"
                      name="payment_account_id"
                      options={paymentAccounts}
                      isLoading={isLoadingAccounts}
                      getOptionLabel={formatPaymentAccountLabel}
                    />
                  </Grid>
                  <Grid item xs={12} sm={6}>
                    <DatePicker name="paid_at" label="Paid Date" />
                  </Grid>
                  <Grid item xs={12} sm={6}>
                    <Select label="Method" name="method" options={GLOBAL.methods} />
                  </Grid>
                  <Grid item xs={12} sm={6}>
                    <Select
                      label="Payment status"
                      name="payment_status"
                      options={GLOBAL.statusPayment}
                    />
                  </Grid>
                  <Grid item xs={12} sm={6} display="flex" alignItems="center">
                    <CheckBox name="verify" label="Verified" />
                  </Grid>
                </>
              )}

              {user && missing > 0 && (isEdit || values.status === 'PAID') && (
                <Grid item xs={12}>
                  <Box display="flex" flexWrap="wrap" alignItems="center" gap={1}>
                    <Typography variant="body2" color="error">
                      The balance is {separateNum(missing)} short.
                    </Typography>
                    {closing && (
                      <Button size="small" onClick={() => setSome({ ...closing, is_debt: false })}>
                        Add to discount
                      </Button>
                    )}
                    {!isEdit && <CheckBox name="is_debt" label="Allow this debt" />}
                  </Box>
                </Grid>
              )}
            </Grid>
            <DialogActions>
              <Button
                variant="text"
                color="inherit"
                onClick={() => refrence.current.changeStatus()}
              >
                Cancel
              </Button>
              <Button type="submit" isLoading={isSaving} disabled={isSaving}>
                {isEdit ? 'Save' : 'Create order'}
              </Button>
            </DialogActions>
          </Form>
        );
      }}
    </Formik>
  );
};

export default memo(AddEdit);
