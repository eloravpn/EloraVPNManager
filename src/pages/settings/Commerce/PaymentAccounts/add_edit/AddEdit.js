import { memo, useEffect, useState } from 'react';
import { Box, DialogActions, Grid, Stack, Typography } from '@mui/material';
import { Form, Formik } from 'formik';
import TextField from 'components/formik/textfield';
import CheckBox from 'components/formik/checkbox';
import Button from 'components/button';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import * as yup from 'yup';
import UserSelect from 'pages/components/select/users';
import useUsers from '../../../../../hooks/useUsers';
import UserInfo from '../../../../components/user_info';
import { optionalBonusNumber, toNullableInt } from './bonusFields';

const initialForm = {
  card_number: '',
  account_number: '',
  shaba: '',
  owner_name: '',
  bank_name: '',
  owner_family: '',
  payment_notice: '',
  enable: true,
  min_payment_for_bot: 0,
  max_daily_transactions: 100,
  min_payment_amount: 0,
  max_daily_amount: 1000000000,
  min_daily_amount: 0,
  bonus_threshold: '',
  bonus_percent: '',
  user_id: null
};

const validationSchema = yup.object({
  card_number: yup.string().required().length(16, 'Card number must be exactly 16 digits'),
  account_number: yup.string().nullable().max(24, 'Account number must be at most 24 characters'),
  owner_name: yup.string().required('Owner name is required'),
  bank_name: yup.string().required('Bank name is required'),
  owner_family: yup.string().required('Owner family name is required'),
  shaba: yup.string().nullable(),
  min_payment_for_bot: yup.number().min(0),
  max_daily_transactions: yup.number().min(0),
  min_payment_amount: yup.number().min(0),
  max_daily_amount: yup.number().min(0),
  min_daily_amount: yup.number().min(0),
  bonus_threshold: optionalBonusNumber(Number.MAX_SAFE_INTEGER),
  bonus_percent: optionalBonusNumber(100),
  user_id: yup.number().nullable()
});

const AddEdit = (props) => {
  const { refrence, initial, createRow, editRow } = props;
  const [postDataLoading, setPostDataLoading] = useState(false);
  const { getUser, user, isLoading: isLoadingUser } = useUsers();

  const handleCreate = (values) => {
    setPostDataLoading(true);
    HttpService()
      .post(api.paymentAccounts, values)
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

  useEffect(() => {
    if (initial.user_id) getUser(initial.user_id);
    return () => {};
  }, []);

  const handleEdit = (values) => {
    setPostDataLoading(true);
    HttpService()
      .put(`${api.paymentAccounts}/${initial?.id}`, values)
      .then((res) => {
        Http.success(res);
        refrence.current.changeStatus();
        editRow(res.data);
      })
      .catch((err) => Http.error(err))
      .finally(() => {
        setPostDataLoading(false);
      });
  };

  return (
    <Formik
      enableReinitialize
      initialValues={{
        ...(initial || initialForm),
        bonus_threshold: initial?.bonus_threshold ?? '',
        bonus_percent: initial?.bonus_percent ?? ''
      }}
      validationSchema={validationSchema}
      onSubmit={(values) => {
        const payload = {
          ...values,
          bonus_threshold: toNullableInt(values.bonus_threshold),
          bonus_percent: toNullableInt(values.bonus_percent)
        };
        initial.id ? handleEdit(payload) : handleCreate(payload);
      }}
    >
      {({ setFieldValue, values }) => (
        <Form>
          <Grid container spacing={2}>
            <Grid item xs={12}>
              {!!values.user_id && (
                <UserInfo user={user} isLoading={isLoadingUser} showAccount={false}></UserInfo>
              )}
              <UserSelect name="user_id" label="User" />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField name="owner_name" label="Owner Name" />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField name="owner_family" label="Owner Family Name" />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField name="bank_name" label="Bank Name" />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField name="card_number" label="Card Number" />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField name="account_number" label="Account Number" />
            </Grid>

            <Grid item xs={12} md={6}>
              <TextField name="min_payment_for_bot" label="Minimum Payment for Bot" type="number" />
            </Grid>

            <Grid item xs={12} md={12}>
              <TextField name="shaba" label="Shaba Number" />
            </Grid>

            <Grid item xs={12} md={6}>
              <TextField
                name="bonus_threshold"
                label="Bonus Threshold (Toman)"
                type="number"
                helperText="Top-ups above this amount earn the bonus. Leave empty for no bonus."
              />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField
                name="bonus_percent"
                label="Bonus Percent"
                type="number"
                helperText="Whole number from 0 to 100."
              />
            </Grid>

            <Grid item xs={12} md={6}>
              <TextField
                name="max_daily_transactions"
                label="Max Daily Transactions"
                type="number"
              />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField name="min_payment_amount" label="Min Daily Amount" type="number" />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField name="max_daily_amount" label="Max Daily Amount" type="number" />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField name="min_daily_amount" label="Min Daily Amount" type="number" />
            </Grid>
            <Grid item xs={12}>
              <CheckBox name="enable" label="Enable Account" />
            </Grid>
            <Grid item xs={12} md={12}>
              <TextField
                id={'payment_notice'}
                name={'payment_notice'}
                label="Payment Notice"
                type="text"
                minRows={4}
                multiline
              />
            </Grid>
          </Grid>
          <DialogActions>
            <Button
              autoFocus
              variant="outlined"
              type="submit"
              isLoading={postDataLoading}
              color="primary"
            >
              {initial.id ? 'Update' : 'Create'}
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
      )}
    </Formik>
  );
};

export default memo(AddEdit);
