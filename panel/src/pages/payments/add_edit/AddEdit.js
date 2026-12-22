import {
  Alert,
  Box,
  DialogActions,
  Divider,
  Grid,
  Paper,
  Stack,
  ToggleButton,
  ToggleButtonGroup,
  Typography
} from '@mui/material';
import Button from 'components/button';
import Autocomplete from 'components/formik/autocomplete';
import CheckBox from 'components/formik/checkbox';
import DatePicker from 'components/formik/date_picker';
import Select from 'components/formik/select';
import TextField from 'components/formik/textfield';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';
import GLOBAL from 'components/variables';
import { Form, Formik } from 'formik';
import useOrders from 'hooks/useOrders';
import usePaymentAccounts from 'hooks/usePaymentAccounts';
import useUsers from 'hooks/useUsers';
import ServicesSelect from 'pages/components/select/services';
import UserSelect from 'pages/components/select/users';
import UserInfo from 'pages/components/user_info';
import { OrderInfo } from 'pages/components/user_info/OrderInfo';
import { Fragment, memo, useEffect, useState } from 'react';
import { convertByteToInt, convertToByte, formValues, getDayPersian, separateNum } from 'utils';
import * as yup from 'yup';
import { canEditOrder } from 'pages/orders/rules';
import { calculateDiscounts, formatPaymentAccountLabel } from './discountUtils';

const editInitialForm = {
  user_id: 0,
  order_id: 0,
  verify: true,
  payment_account_id: 0,
  paid_at: new Date().getTime(),
  total: 0,
  method: 'MONEY_ORDER',
  status: 'PAID'
};

const createInitialForm = {
  user_id: 0,
  order_id: null,
  account_id: null,
  service_id: null,
  payment_account_id: null,
  paid_at: new Date().getTime(),
  verify: true,
  total: 0,
  service_discount: 0,
  extra_discount: 0,
  discount_percent: 0,
  duration: 30,
  data_limit: 0,
  ip_limit: 0,
  method: 'MONEY_ORDER',
  status: 'PAID',
  order_status: 'PAID',
  is_debt: false
};

const validationSchema = yup.object({
  user_id: yup
    .number()
    .typeError('Please select a user')
    .moreThan(0, 'Please select a user')
    .required('Please select a user'),
  total: yup
    .number()
    .typeError('Amount must be a number')
    .min(0, 'Amount cannot be negative')
    .required('Amount is required'),
  extra_discount: yup
    .number()
    .typeError('Discount must be a number')
    .min(0, 'Discount cannot be negative'),
  discount_percent: yup
    .number()
    .typeError('Percentage must be a number')
    .min(0, 'Must be between 0 and 100')
    .max(100, 'Must be between 0 and 100'),
  method: yup.string().required('Method is required'),
  status: yup.string().required('Status is required')
});

const AddEdit = (props) => {
  const { refrence, initial, createRow, editRow } = props;
  const isEditMode = Boolean(initial?.id);

  const [mode, setMode] = useState(isEditMode ? 'standalone' : 'with_order');
  const [postDataLoading, setPostDataLoading] = useState(false);
  const [selectedUser, setSelectedUser] = useState(null);
  const [selectedService, setSelectedService] = useState(null);

  const { getUser, user, setUser, isLoading: isLoadingUser } = useUsers();
  const { orders, isLoading: isLoadingOrders, getOrders } = useOrders();
  const {
    paymentAccounts,
    isLoading: isLoadingPaymentAccounts,
    getPaymentAccounts
  } = usePaymentAccounts();

  useEffect(() => {
    setMode(initial?.id ? 'standalone' : 'with_order');
    setSelectedService(null);
    if (initial?.user_id) {
      setSelectedUser(null);
      getOrders({ user_id: initial.user_id, sort: '-modified' });
      getUser(initial.user_id);
    } else {
      setSelectedUser(null);
      setUser(false);
    }
    getPaymentAccounts();
    return () => {};
  }, [initial?.id, initial?.user_id]);

  const activeUser = selectedUser || (user?.id ? user : null);
  const userAccounts = activeUser?.accounts || [];

  const handleCreateWithOrder = (values) => {
    setPostDataLoading(true);
    const payload = {
      user_id: Number(values.user_id),
      payment_account_id: values.payment_account_id ? Number(values.payment_account_id) : null,
      paid_at: values.paid_at,
      verify: Boolean(values.verify),
      method: values.method,
      status: values.status,
      discount_percent: Number(values.discount_percent) || 0,
      account_id: values.account_id ? Number(values.account_id) : null,
      service_id: values.service_id ? Number(values.service_id) : null,
      duration: Number(values.duration) || 1,
      data_limit: selectedService
        ? Number(selectedService.data_limit) || 0
        : convertToByte(Number(values.data_limit) || 0),
      ip_limit: Number(values.ip_limit) || 0,
      total: Number(values.total) || 0,
      total_discount_amount: Number(values.service_discount) || 0,
      extra_discount: Number(values.extra_discount) || 0,
      order_status: values.order_status || 'PAID',
      is_debt: Boolean(values.is_debt)
    };

    HttpService()
      .post(api.paymentWithOrder, payload)
      .then((res) => {
        Http.success(res);
        refrence.current.changeStatus();
        createRow && createRow(res.data?.payment || res.data);
      })
      .catch((err) => Http.error(err))
      .finally(() => {
        setPostDataLoading(false);
      });
  };

  const handleCreateStandalone = (values) => {
    setPostDataLoading(true);
    const breakdown = calculateDiscounts({
      grossTotal: values.total,
      discountPercent: values.discount_percent
    });
    const payload = {
      user_id: Number(values.user_id),
      order_id: values.order_id ? Number(values.order_id) : null,
      payment_account_id: values.payment_account_id ? Number(values.payment_account_id) : null,
      paid_at: values.paid_at,
      verify: Boolean(values.verify),
      total: breakdown.finalPayable,
      method: values.method,
      status: values.status
    };

    HttpService()
      .post(api.payments, payload)
      .then((res) => {
        Http.success(res);
        refrence.current.changeStatus();
        createRow && createRow(res.data);
      })
      .catch((err) => Http.error(err))
      .finally(() => {
        setPostDataLoading(false);
      });
  };

  const handleEdit = (values) => {
    setPostDataLoading(true);
    HttpService()
      .put(`${api.payments}/${initial?.id}`, formValues(editInitialForm, values))
      .then((res) => {
        Http.success(res);
        refrence.current.changeStatus();
        editRow && editRow(res.data);
      })
      .catch((err) => Http.error(err))
      .finally(() => {
        setPostDataLoading(false);
      });
  };

  const formInitialValues = isEditMode
    ? { ...editInitialForm, ...initial, extra_discount: 0, discount_percent: 0 }
    : createInitialForm;

  return (
    <Formik
      enableReinitialize
      initialValues={formInitialValues}
      validationSchema={validationSchema}
      onSubmit={(values, { setFieldError }) => {
        if (isEditMode) {
          handleEdit(values);
        } else if (mode === 'with_order') {
          if (values.order_status === 'PAID' && !values.service_id) {
            setFieldError('service_id', 'Choose a service: an order without one cannot be paid');
            return;
          }
          handleCreateWithOrder(values);
        } else {
          handleCreateStandalone(values);
        }
      }}
    >
      {({ values, setFieldValue }) => {
        const isLockedEdit = isEditMode && initial.status !== 'PENDING';
        const isCombinedMode = !isEditMode && mode === 'with_order';

        const breakdown = calculateDiscounts({
          grossTotal: values.total,
          serviceDiscount: isCombinedMode ? values.service_discount : 0,
          fixedDiscount: isCombinedMode ? values.extra_discount : 0,
          discountPercent: values.discount_percent
        });

        return (
          <Form>
            {!isEditMode && (
              <Box display="flex" justifyContent="center" mb={2}>
                <ToggleButtonGroup
                  color="primary"
                  size="small"
                  exclusive
                  value={mode}
                  onChange={(_, nextMode) => {
                    if (nextMode && nextMode !== mode) {
                      setMode(nextMode);
                      setSelectedService(null);
                      setFieldValue('service_id', null);
                      setFieldValue('account_id', null);
                      setFieldValue('order_id', null);
                      setFieldValue('total', 0);
                      setFieldValue('service_discount', 0);
                      setFieldValue('extra_discount', 0);
                      setFieldValue('discount_percent', 0);
                    }
                  }}
                >
                  <ToggleButton value="with_order">Payment + Order</ToggleButton>
                  <ToggleButton value="standalone">Standalone Payment</ToggleButton>
                </ToggleButtonGroup>
              </Box>
            )}

            {isLockedEdit && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                This payment is {initial.status.toLowerCase()} and cannot be changed. To undo a paid
                payment, use &quot;Reverse payment&quot; in the list.
              </Alert>
            )}

            {activeUser && (
              <UserInfo user={activeUser} isLoading={isLoadingUser} showAccount={false} />
            )}

            <Grid container spacing={2} rowSpacing={2} justifyContent="center">
              {!isEditMode && (
                <Grid item xs={12}>
                  <UserSelect
                    name="user_id"
                    label="Select User"
                    onChange={(pickedUser) => {
                      if (!pickedUser) {
                        setSelectedUser(null);
                        setFieldValue('order_id', null);
                        setFieldValue('account_id', null);
                        return;
                      }
                      setSelectedUser(pickedUser);
                      setFieldValue('order_id', null);
                      setFieldValue('account_id', null);
                      getOrders({ user_id: pickedUser.id, sort: '-modified' });
                    }}
                  />
                </Grid>
              )}

              {activeUser && (
                <Grid item xs={12}>
                  <OrderInfo
                    orders={orders}
                    user={activeUser}
                    balance={activeUser?.balance || 0}
                    isLoading={isLoadingOrders}
                  />
                </Grid>
              )}

              {isCombinedMode ? (
                <>
                  <Grid item xs={12}>
                    <ServicesSelect
                      label="Service"
                      name="service_id"
                      onChange={(svc) => {
                        setSelectedService(svc);
                        setFieldValue('total', Number(svc?.price) || 0);
                        setFieldValue('service_discount', Number(svc?.discount) || 0);
                        setFieldValue('duration', Number(svc?.duration) || 30);
                        setFieldValue('ip_limit', Number(svc?.ip_limit) || 0);
                      }}
                      onClear={() => {
                        setSelectedService(null);
                        setFieldValue('service_discount', 0);
                      }}
                    />
                  </Grid>

                  <Grid item xs={12}>
                    <Autocomplete
                      label="Account (optional — leave empty for new)"
                      name="account_id"
                      options={userAccounts}
                      getOptionLabel={(option) =>
                        `#${option.id} | ${option.email || option.service_title || 'Account'} (${convertByteToInt(
                          option.used_traffic
                        ).toFixed(1)}/${convertByteToInt(option.data_limit).toFixed(1)} GB)`
                      }
                      renderOption={(optionProps, option) => (
                        <Fragment key={option.id}>
                          <li {...optionProps}>
                            <Box>
                              <Typography variant="body2" fontWeight={600}>
                                #{option.id} — {option.email || option.service_title || 'Account'}
                              </Typography>
                              <Typography variant="caption" color="text.secondary">
                                Usage: {convertByteToInt(option.used_traffic).toFixed(1)} /{' '}
                                {convertByteToInt(option.data_limit).toFixed(1)} GB | Expires:{' '}
                                {option.expired_at ? getDayPersian(option.expired_at) : 'Unlimited'}
                              </Typography>
                            </Box>
                          </li>
                          <Divider />
                        </Fragment>
                      )}
                    />
                  </Grid>

                  {!selectedService && (
                    <>
                      <Grid item xs={12} sm={4}>
                        <TextField label="Base Order Price" price name="total" />
                      </Grid>
                      <Grid item xs={6} sm={4}>
                        <TextField label="Duration (Days)" type="number" name="duration" />
                      </Grid>
                      <Grid item xs={6} sm={4}>
                        <TextField label="Data Limit (GB)" type="number" name="data_limit" />
                      </Grid>
                    </>
                  )}

                  <Grid item xs={12} sm={6}>
                    <TextField
                      label="Order Fixed Discount"
                      helperText="Deducted before % discount"
                      price
                      name="extra_discount"
                    />
                  </Grid>

                  <Grid item xs={12} sm={6}>
                    <TextField
                      label="Payment Discount (%)"
                      helperText="0–100%, applied after fixed discount"
                      type="number"
                      name="discount_percent"
                    />
                  </Grid>
                </>
              ) : (
                <>
                  <Grid item xs={12}>
                    <Autocomplete
                      getOptionLabel={(option) =>
                        `#${option.id} | ${option?.service?.name || 'Custom'} | ${separateNum(
                          option.total
                        )} | ${option.status}`
                      }
                      renderOption={(optionProps, option) => (
                        <Fragment key={option.id}>
                          <li {...optionProps}>
                            <Box>
                              <Typography variant="body2" fontWeight={600}>
                                #{option.id} — {option?.service?.name || 'Custom Order'} (
                                {option.status})
                              </Typography>
                              <Typography variant="caption" color="text.secondary">
                                Amount: {separateNum(option.total)} | Limit:{' '}
                                {convertByteToInt(option.data_limit).toFixed(1)} GB
                              </Typography>
                            </Box>
                          </li>
                          <Divider />
                        </Fragment>
                      )}
                      label="Linked Order (optional)"
                      name="order_id"
                      options={orders}
                      disabled={isLockedEdit}
                      isLoading={isLoadingOrders}
                      onChange={(order) => {
                        if (!order) return;
                        setFieldValue(
                          'total',
                          Number(order.total) - Number(order.total_discount_amount || 0)
                        );
                        if (order.user_id) setFieldValue('user_id', order.user_id);
                        if (order.user) setSelectedUser(order.user);
                      }}
                    />
                  </Grid>

                  {canEditOrder(orders?.find((order) => order.id === values.order_id)) && (
                    <Grid item xs={12}>
                      <Alert severity="info">
                        This only adds to the balance; the order stays unpaid. To pay it, use
                        &quot;Take payment&quot; on the Orders page instead.
                      </Alert>
                    </Grid>
                  )}

                  <Grid item xs={12} sm={isEditMode ? 12 : 7}>
                    <TextField label="Amount" price name="total" disabled={isLockedEdit} />
                  </Grid>

                  {!isEditMode && (
                    <Grid item xs={12} sm={5}>
                      <TextField
                        label="Payment Discount (%)"
                        type="number"
                        name="discount_percent"
                      />
                    </Grid>
                  )}
                </>
              )}

              <Grid item xs={12}>
                <Autocomplete
                  getOptionLabel={(option) => formatPaymentAccountLabel(option)}
                  renderOption={(optionProps, option) => (
                    <Fragment key={option.id}>
                      <li {...optionProps}>
                        <Box>
                          <Typography variant="body2" fontWeight={600}>
                            {formatPaymentAccountLabel(option)}
                          </Typography>
                        </Box>
                      </li>
                      <Divider />
                    </Fragment>
                  )}
                  label="Payment Account"
                  name="payment_account_id"
                  options={paymentAccounts}
                  isLoading={isLoadingPaymentAccounts}
                  disabled={isLockedEdit}
                />
              </Grid>

              <Grid item xs={12} sm={6}>
                <DatePicker name="paid_at" label="Paid Date" disabled={isLockedEdit} />
              </Grid>

              <Grid item xs={12} sm={6}>
                <Select
                  label="Method"
                  name="method"
                  options={GLOBAL.methods}
                  disabled={isLockedEdit}
                />
              </Grid>

              <Grid item xs={12} sm={isCombinedMode ? 4 : 6}>
                <Select
                  label="Payment Status"
                  name="status"
                  options={GLOBAL.statusPayment}
                  disabled={isLockedEdit}
                />
              </Grid>

              {isCombinedMode && (
                <Grid item xs={12} sm={4}>
                  <Select
                    label="Order Status"
                    name="order_status"
                    options={GLOBAL.statusOrderCreate}
                  />
                </Grid>
              )}

              <Grid item xs={6} sm={isCombinedMode ? 2 : 6} display="flex" alignItems="center">
                <CheckBox name="verify" label="Verified" disabled={isLockedEdit} />
              </Grid>

              {isCombinedMode && (
                <Grid item xs={6} sm={2} display="flex" alignItems="center">
                  <CheckBox name="is_debt" label="Debt" />
                </Grid>
              )}

              {!isEditMode && (
                <Grid item xs={12}>
                  <Paper variant="outlined" sx={{ p: 1.5, bgcolor: 'background.default' }}>
                    <Stack spacing={0.5}>
                      <Box display="flex" justifyContent="space-between">
                        <Typography variant="body2" color="text.secondary">
                          Gross Amount
                        </Typography>
                        <Typography variant="body2">{separateNum(breakdown.grossTotal)}</Typography>
                      </Box>
                      {breakdown.serviceDiscount > 0 && (
                        <Box display="flex" justifyContent="space-between">
                          <Typography variant="body2" color="text.secondary">
                            Service Discount
                          </Typography>
                          <Typography variant="body2" color="success.main">
                            -{separateNum(breakdown.serviceDiscount)}
                          </Typography>
                        </Box>
                      )}
                      {breakdown.fixedDiscount > 0 && (
                        <Box display="flex" justifyContent="space-between">
                          <Typography variant="body2" color="text.secondary">
                            Order Fixed Discount
                          </Typography>
                          <Typography variant="body2" color="success.main">
                            -{separateNum(breakdown.fixedDiscount)}
                          </Typography>
                        </Box>
                      )}
                      {breakdown.percentDiscountAmount > 0 && (
                        <Box display="flex" justifyContent="space-between">
                          <Typography variant="body2" color="text.secondary">
                            Payment Discount ({breakdown.discountPercent}%)
                          </Typography>
                          <Typography variant="body2" color="success.main">
                            -{separateNum(breakdown.percentDiscountAmount)}
                          </Typography>
                        </Box>
                      )}
                      <Divider />
                      <Box display="flex" justifyContent="space-between">
                        <Typography variant="subtitle2" fontWeight={700}>
                          Final Payable
                        </Typography>
                        <Typography variant="subtitle2" fontWeight={700} color="primary">
                          {separateNum(breakdown.finalPayable)}
                        </Typography>
                      </Box>
                    </Stack>
                  </Paper>
                </Grid>
              )}
            </Grid>

            <DialogActions>
              <Button
                variant="outlined"
                type="submit"
                isLoading={postDataLoading}
                color="primary"
                disabled={isLockedEdit}
              >
                {isEditMode
                  ? 'Save Changes'
                  : isCombinedMode
                    ? 'Submit Payment & Order'
                    : 'Submit Payment'}
              </Button>
              <Button
                variant="outlined"
                color="error"
                onClick={() => refrence.current.changeStatus()}
              >
                Cancel
              </Button>
            </DialogActions>
          </Form>
        );
      }}
    </Formik>
  );
};

export default memo(AddEdit);
