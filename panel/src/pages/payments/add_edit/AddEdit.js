import { Alert, Box, DialogActions, Divider, Grid, Typography } from '@mui/material';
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
import UserSelect from 'pages/components/select/users';
import UserInfo from 'pages/components/user_info';
import { OrderInfo } from 'pages/components/user_info/OrderInfo';
import { Fragment, memo, useEffect, useState } from 'react';
import { convertByteToInt, formValues, separateNum } from 'utils';
import * as yup from 'yup';
import { canEditOrder } from 'pages/orders/rules';
import { isConfirmed, waitsForApproval } from '../columns';
import PriceSummary from './PriceSummary';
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
  payment_account_id: null,
  paid_at: new Date().getTime(),
  verify: true,
  total: 0,
  discount_percent: 0,
  method: 'MONEY_ORDER',
  status: 'PAID'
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
  discount_percent: yup
    .number()
    .typeError('Percentage must be a number')
    .min(0, 'Must be between 0 and 100')
    .max(100, 'Must be between 0 and 100'),
  method: yup.string().required('Method is required'),
  status: yup.string().required('Status is required')
});

const AddEdit = (props) => {
  const { refrence, initial, onDone } = props;
  const isEditMode = Boolean(initial?.id);

  const [postDataLoading, setPostDataLoading] = useState(false);
  const [selectedUser, setSelectedUser] = useState(null);
  // when the form opened, not when the panel was loaded
  const [openedAt] = useState(() => new Date().getTime());

  const { getUser, user, setUser, isLoading: isLoadingUser } = useUsers();
  const { orders, isLoading: isLoadingOrders, getOrders } = useOrders();
  const {
    paymentAccounts,
    isLoading: isLoadingPaymentAccounts,
    getPaymentAccounts
  } = usePaymentAccounts();

  useEffect(() => {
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

  const handleCreate = (values) => {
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
        onDone(res.data);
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
        onDone(res.data);
      })
      .catch((err) => Http.error(err))
      .finally(() => {
        setPostDataLoading(false);
      });
  };

  const formInitialValues = isEditMode
    ? { ...editInitialForm, ...initial, discount_percent: 0 }
    : { ...createInitialForm, paid_at: openedAt };

  return (
    <Formik
      enableReinitialize
      initialValues={formInitialValues}
      validationSchema={validationSchema}
      onSubmit={isEditMode ? handleEdit : handleCreate}
    >
      {({ values, setFieldValue }) => {
        const isLockedEdit = isEditMode && initial.status !== 'PENDING';

        const breakdown = calculateDiscounts({
          grossTotal: values.total,
          discountPercent: values.discount_percent
        });

        return (
          <Form>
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
                        return;
                      }
                      setSelectedUser(pickedUser);
                      setFieldValue('order_id', null);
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
                    This only adds to the balance; the order stays unpaid. To pay it, use &quot;Take
                    payment&quot; on the Orders page instead.
                  </Alert>
                </Grid>
              )}

              {isEditMode && waitsForApproval(initial) && (
                <Grid item xs={12}>
                  <Alert
                    severity="info"
                    action={
                      <Button
                        variant="text"
                        color="inherit"
                        size="small"
                        onClick={() => setFieldValue('total', initial.submitted_amount)}
                      >
                        Use this amount
                      </Button>
                    }
                  >
                    The customer submitted {separateNum(initial.submitted_amount)} in the bot. Check
                    the receipt, then enter the amount that arrived.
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
                    inputProps={{ step: 'any' }}
                  />
                </Grid>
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

              <Grid item xs={12} sm={6}>
                <Select
                  label="Payment Status"
                  name="status"
                  options={GLOBAL.statusPayment}
                  disabled={isLockedEdit}
                />
              </Grid>

              <Grid item xs={12} sm={6} display="flex" alignItems="center">
                <CheckBox
                  name="verify"
                  // on by default for a bot top-up: it counts only once the payment is approved
                  label={
                    initial?.verify && !isConfirmed(initial)
                      ? 'Mark verified when saved as Paid'
                      : 'Verified'
                  }
                  disabled={isLockedEdit}
                />
              </Grid>

              {!isEditMode && (
                <Grid item xs={12}>
                  <PriceSummary breakdown={breakdown} />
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
              <Button
                type="submit"
                isLoading={postDataLoading}
                color="primary"
                disabled={isLockedEdit}
              >
                {isEditMode ? 'Save Changes' : 'Submit Payment'}
              </Button>
            </DialogActions>
          </Form>
        );
      }}
    </Formik>
  );
};

export default memo(AddEdit);
