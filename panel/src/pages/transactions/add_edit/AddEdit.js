import { memo, useEffect, useState } from 'react';
import { DialogActions, Stack } from '@mui/material';
import { Form, Formik } from 'formik';
import TextField from 'components/formik/textfield';
import * as yup from 'yup';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';
import Button from 'components/button';
import { BalanceChange } from 'pages/components/correction';
import UserSelect from 'pages/components/select/users';
import useUsers from 'hooks/useUsers';
import Select from 'components/formik/select';
import { uuidGenerator } from 'utils';

export const KINDS = [
  { id: 'CREDIT', name: 'Adjustment: add to the balance' },
  { id: 'DEBIT', name: 'Adjustment: take from the balance' },
  { id: 'BONUS', name: 'Bonus' }
];

export const signedAmount = ({ kind, amount }) =>
  (Number(amount) || 0) * (kind === 'DEBIT' ? -1 : 1);

const validationSchema = yup.object({
  user_id: yup.number().nullable().required('Select a customer').min(1, 'Select a customer'),
  amount: yup
    .number()
    .typeError('Enter an amount')
    .integer('Enter a whole number')
    .moreThan(0, 'The amount must be above zero')
    .required('Enter an amount'),
  reason: yup.string().trim().min(3, 'Write a short reason').max(300).required('Write a reason')
});

const AddEdit = ({ refrence, initial, createRow }) => {
  const [postDataLoading, setPostDataLoading] = useState(false);
  // one per opened form: the server books a repeated click or retry only once
  const [requestId] = useState(uuidGenerator);
  const { getUser, user, setUser } = useUsers();

  useEffect(() => {
    if (initial?.user_id) getUser(initial.user_id);
  }, []);

  const handleCreate = (values) => {
    setPostDataLoading(true);
    HttpService()
      .post(api.transactions, {
        user_id: values.user_id,
        type: values.kind === 'BONUS' ? 'BONUS' : 'ADJUSTMENT',
        amount: signedAmount(values),
        reason: values.reason.trim(),
        request_id: requestId
      })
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

  return (
    <Formik
      initialValues={{
        user_id: initial?.user_id || null,
        kind: initial?.amount < 0 ? 'DEBIT' : 'CREDIT',
        amount: initial?.amount ? Math.abs(initial.amount) : '',
        reason: ''
      }}
      validationSchema={validationSchema}
      onSubmit={handleCreate}
    >
      {({ values }) => (
        <Form>
          <Stack spacing={2}>
            <UserSelect name="user_id" label="Customer" onChange={(picked) => setUser(picked)} />
            <Select label="Type" name="kind" options={KINDS} />
            <TextField label="Amount" name="amount" price />
            <TextField
              label="Reason (the customer sees it)"
              name="reason"
              multiline
              rows={3}
              inputProps={{ maxLength: 300 }}
            />
            {user && <BalanceChange balance={user.balance || 0} change={signedAmount(values)} />}
          </Stack>
          <DialogActions>
            <Button variant="outlined" type="submit" isLoading={postDataLoading} color="primary">
              Submit
            </Button>
            <Button
              variant="outlined"
              color="error"
              onClick={() => refrence.current.changeStatus()}
            >
              Close
            </Button>
          </DialogActions>
        </Form>
      )}
    </Formik>
  );
};

export default memo(AddEdit);
