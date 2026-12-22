import { Alert, DialogActions, Stack } from '@mui/material';
import Button from 'components/button';
import Autocomplete from 'components/formik/autocomplete';
import CheckBox from 'components/formik/checkbox';
import DatePicker from 'components/formik/date_picker';
import Select from 'components/formik/select';
import TextField from 'components/formik/textfield';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import Loading from 'components/loading';
import Modal from 'components/modal_v2';
import GLOBAL from 'components/variables';
import { Form, Formik } from 'formik';
import usePaymentAccounts from 'hooks/usePaymentAccounts';
import useUsers from 'hooks/useUsers';
import { BalanceChange, RecentChanges } from 'pages/components/correction';
import { formatPaymentAccountLabel } from 'pages/payments/add_edit/discountUtils';
import { forwardRef, useImperativeHandle, useRef, useState } from 'react';
import { separateNum, uuidGenerator } from 'utils';
import * as yup from 'yup';

/** One window per action: loads what it needs, posts to `orders/<id>/<action>`. */
const useOrderAction = (ref, action, onDone, load) => {
  const modalRef = useRef();
  const requestRef = useRef(0);
  const [order, setOrder] = useState(null);
  const [data, setData] = useState(null);

  useImperativeHandle(ref, () => ({
    open(row) {
      const request = ++requestRef.current;
      setOrder(row);
      setData(null);
      modalRef.current.open();
      load(row)
        .then((loaded) => request === requestRef.current && setData(loaded))
        .catch((err) => {
          if (request !== requestRef.current) return;
          Http.error(err);
          modalRef.current.close();
        });
    }
  }));

  const submit = (payload) =>
    HttpService()
      .post(`${api.orders}/${order.id}/${action}`, payload)
      .then((res) => {
        Http.success(res);
        modalRef.current.close();
        onDone(res.data);
      })
      .catch((err) => Http.error(err));

  return { modalRef, order, data, submit };
};

const getPreview = (action) => (row) =>
  HttpService()
    .get(`${api.orders}/${row.id}/${action}-preview`)
    .then((res) => res.data);

const Buttons = ({ onClose, label, color, isSubmitting, disabled }) => (
  <DialogActions>
    <Button variant="text" onClick={onClose}>
      Close
    </Button>
    <Button
      type="submit"
      color={color}
      isLoading={isSubmitting}
      disabled={isSubmitting || disabled}
    >
      {label}
    </Button>
  </DialogActions>
);

const amountField = yup
  .number()
  .typeError('Enter an amount')
  .integer('Enter a whole number')
  .required('Enter an amount');

export const TakePayment = forwardRef(({ onDone }, ref) => {
  const { paymentAccounts, isLoading, getPaymentAccounts } = usePaymentAccounts();
  const { modalRef, order, data, submit } = useOrderAction(ref, 'pay', onDone, (row) => {
    getPaymentAccounts();
    return getPreview('pay')(row);
  });
  const close = () => modalRef.current.close();

  return (
    <Modal ref={modalRef} popup maxWidth="sm" title={`Take payment for order #${order?.id}`}>
      {data ? (
        <Formik
          initialValues={{
            amount: data.missing,
            payment_account_id: null,
            method: 'MONEY_ORDER',
            paid_at: new Date(),
            is_debt: false
          }}
          validationSchema={yup.object({
            amount: amountField.min(0, 'The amount cannot be negative')
          })}
          onSubmit={(values) =>
            submit({ ...values, amount: Number(values.amount), price: data.price })
          }
        >
          {({ values, isSubmitting }) => {
            const amount = Number(values.amount) || 0;
            const change = amount - data.price;
            const leavesDebt = data.price > 0 && data.balance + change < 0;
            return (
              <Form>
                <Stack spacing={2}>
                  <Alert severity="info">Price of the order: {separateNum(data.price)}</Alert>
                  <TextField
                    name="amount"
                    label="Received from the customer now"
                    helperText="0 pays from the balance only"
                    price
                  />
                  {amount > 0 && (
                    <>
                      <Autocomplete
                        name="payment_account_id"
                        label="Payment Account"
                        options={paymentAccounts}
                        isLoading={isLoading}
                        getOptionLabel={formatPaymentAccountLabel}
                      />
                      <Select name="method" label="Method" options={GLOBAL.methods} />
                      <DatePicker name="paid_at" label="Paid Date" />
                    </>
                  )}
                  <BalanceChange balance={data.balance} change={change} />
                  {leavesDebt && <CheckBox name="is_debt" label="Allow this debt" />}
                </Stack>
                <Buttons
                  onClose={close}
                  label="Mark as paid"
                  isSubmitting={isSubmitting}
                  disabled={leavesDebt && !values.is_debt}
                />
              </Form>
            );
          }}
        </Formik>
      ) : (
        <Loading size={35} />
      )}
    </Modal>
  );
});

const refundedService = ({ account_email: email, turns_off: turnsOff }) => {
  if (turnsOff)
    return `The service ${email} will be turned off, also after a part refund. To give money back and keep it on, use an adjustment on the Transactions page.`;
  if (email) return `The service ${email} stays as it is: it is off, or a later order runs on it.`;
  return 'No service of this customer is linked to this order, so none is turned off.';
};

export const RefundOrder = forwardRef(({ onDone }, ref) => {
  const { modalRef, order, data, submit } = useOrderAction(ref, 'refund', onDone, (row) =>
    // one id per opened window: a repeated click or retry refunds once
    getPreview('refund')(row).then((preview) => ({ ...preview, request_id: uuidGenerator() }))
  );
  const close = () => modalRef.current.close();

  return (
    <Modal ref={modalRef} popup maxWidth="sm" title={`Refund order #${order?.id}`}>
      {data ? (
        <Formik
          initialValues={{ amount: data.change, reason: '' }}
          validationSchema={yup.object({
            amount: amountField
              .moreThan(0, 'The amount must be above zero')
              .max(data.change, `At most ${separateNum(data.change)} can be refunded`),
            reason: yup.string().trim().min(3, 'Write a short reason').required('Write a reason')
          })}
          onSubmit={(values) =>
            submit({
              amount: Number(values.amount),
              reason: values.reason.trim(),
              request_id: data.request_id
            })
          }
        >
          {({ values, isSubmitting }) => (
            <Form>
              <Stack spacing={2}>
                <TextField
                  name="amount"
                  label="Amount to refund"
                  helperText={`At most ${separateNum(data.change)}`}
                  price
                />
                <BalanceChange balance={data.balance} change={Number(values.amount) || 0} />
                <Alert severity={data.turns_off ? 'warning' : 'info'}>
                  {refundedService(data)}
                  {data.starts_order_id &&
                    ` The reserved order #${data.starts_order_id} then starts on it.`}
                </Alert>
                <RecentChanges rows={data.recent_adjustments} />
                <TextField
                  name="reason"
                  label="Reason (the customer sees it)"
                  multiline
                  minRows={2}
                  inputProps={{ maxLength: 300 }}
                />
              </Stack>
              <Buttons
                onClose={close}
                label="Refund this order"
                color="error"
                isSubmitting={isSubmitting}
              />
            </Form>
          )}
        </Formik>
      ) : (
        <Loading size={35} />
      )}
    </Modal>
  );
});

export const CompleteOrder = forwardRef(({ onDone }, ref) => {
  const { user, getUser, setUser, isLoading } = useUsers();
  const { modalRef, order, data, submit } = useOrderAction(ref, 'complete', onDone, (row) => {
    setUser(false);
    getUser(row.user_id);
    return Promise.resolve({ account_id: row.account_id });
  });
  const close = () => modalRef.current.close();

  return (
    <Modal ref={modalRef} popup maxWidth="sm" title={`Complete order #${order?.id} by hand`}>
      {data ? (
        <Formik
          initialValues={{ account_id: data.account_id || null }}
          validationSchema={yup.object({
            account_id: yup.number().nullable().required('Choose an account')
          })}
          onSubmit={submit}
        >
          {({ values, isSubmitting }) => (
            <Form>
              <Stack spacing={2}>
                <Alert severity="warning">
                  Paid orders are normally delivered automatically. Use this only when you already
                  gave the service yourself: it does not create or renew anything.
                </Alert>
                <Autocomplete
                  name="account_id"
                  label="Account given to the customer"
                  options={user?.accounts || []}
                  isLoading={isLoading}
                  getOptionLabel={({ id, email, service_title: title }) =>
                    `#${id} | ${email}${title ? ` | ${title}` : ''}`
                  }
                />
              </Stack>
              <Buttons
                onClose={close}
                label="Mark as completed"
                isSubmitting={isSubmitting}
                disabled={!values.account_id}
              />
            </Form>
          )}
        </Formik>
      ) : (
        <Loading size={35} />
      )}
    </Modal>
  );
});
