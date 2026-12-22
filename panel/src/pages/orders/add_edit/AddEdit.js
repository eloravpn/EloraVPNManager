import {
  AttachEmail,
  AvTimer,
  Close,
  DataUsage,
  Fingerprint,
  MoneyOff,
  NotInterested,
  TaskAlt
} from '@mui/icons-material';
import {
  Alert,
  AlertTitle,
  Box,
  DialogActions,
  Divider,
  Grid,
  IconButton,
  InputAdornment,
  Typography
} from '@mui/material';
import Avatar from 'components/avatar';
import Button from 'components/button';
import Autocomplete from 'components/formik/autocomplete';
import CheckBox from 'components/formik/checkbox';
import Select from 'components/formik/select';
import TextField from 'components/formik/textfield';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import GLOBAL from 'components/variables';
import { Form, Formik, useFormikContext } from 'formik';
import useOrders from 'hooks/useOrders';
import useUsers from 'hooks/useUsers';
import DataLimit from 'pages/components/dataLimit';
import Durations from 'pages/components/durations';
import ServicesSelect from 'pages/components/select/services';
import UserSelect from 'pages/components/select/users';
import UserInfo from 'pages/components/user_info';
import { OrderInfo } from 'pages/components/user_info/OrderInfo';
import { Fragment, memo, useEffect, useState } from 'react';
import {
  convertByteToInt,
  convertToByte,
  getDayPersian,
  getExpireTime,
  separateNum,
  stringAvatar
} from 'utils';
import * as yup from 'yup';
import { orderPrice, planValues } from '../rules';

const initialForm = {
  account_id: 0,
  service_id: '',
  user_id: 0,
  duration: 1,
  total: 0,
  total_discount_amount: 0,
  status: 'PAID',
  data_limit: 0,
  ip_limit: 0,
  extra_discount: 0,
  dis: 0,
  is_debt: false
};

const validationSchema = yup.object({
  user_id: yup.number().required(),
  ip_limit: yup.number(),
  service_id: yup
    .number()
    .transform((value, original) => (original === '' ? null : value))
    .nullable()
    // an order without a service is never delivered
    .when('status', {
      is: 'PAID',
      then: (schema) => schema.required('Choose a service: an order without one cannot be paid')
    }),
  extra_discount: yup.number().min(0, 'Discount cannot be negative')
});

const ExtraField = (props) => {
  const {
    values: { dis, total, total_discount_amount },
    setFieldValue
  } = useFormikContext();

  useEffect(() => {
    // set the value of textC, based on textA and textB
    setFieldValue(props.name, ((+total - +total_discount_amount) * +dis) / 100);
  }, [dis]);

  return <TextField {...props} />;
};

const AddEdit = (props) => {
  const { refrence, initial, createRow, editRow, initialOrder } = props;

  const [postDataLoading, setPostDataLoading] = useState(false);
  const [accounts, setAccounts] = useState([]);
  const [pickedBalance, setPickedBalance] = useState(0);
  const { getUser, user, isLoading: isLoadingUser } = useUsers();
  const balance = user ? user.balance || 0 : pickedBalance;
  const isEdit = Boolean(initial?.id);
  const { orders, isLoading: isLoadingOrders, getOrders } = useOrders();

  useEffect(() => {
    if (initial.user_id) getUser(initial.user_id);
    if (initial.user_id) getOrders({ user_id: initial?.user_id, sort: '-modified' });
    return () => {};
  }, []);

  // a service keeps its size in bytes; only a typed size is in GB
  const plan = ({ service_id, data_limit }) => ({
    service_id: service_id || null,
    data_limit: service_id ? data_limit : convertToByte(data_limit || 0)
  });

  const handleCreate = (values) => {
    setPostDataLoading(true);
    HttpService()
      .post(api.orders, {
        ...values,
        ...plan(values)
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

  const handleEdit = (values) => {
    setPostDataLoading(true);
    HttpService()
      .put(`${api.orders}/${initial.id}`, {
        status: values.status,
        account_id: values.account_id,
        duration: values.duration,
        ip_limit: values.ip_limit,
        total: values.total,
        total_discount_amount: values.total_discount_amount || 0,
        ...plan(values)
      })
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

  const handleBlurUserId = async (user) => {
    setPickedBalance(user?.balance);
    setAccounts(user?.accounts);
    getOrders({ user_id: user?.id, sort: '-modified' });
  };
  const initialValues = {
    ...initialForm,
    ...initial,
    ...(isEdit && {
      data_limit: initial.service_id
        ? initial.data_limit
        : convertByteToInt(initial.data_limit || 0)
    })
  };
  return (
    <>
      <Formik
        enableReinitialize
        initialValues={initialValues}
        validationSchema={validationSchema}
        onSubmit={(values) => {
          isEdit ? handleEdit(values) : handleCreate(values);
        }}
      >
        {({ values, setFieldValue }) => {
          const { price, missing } = orderPrice(values, balance);
          // a new order takes the extra discount; an edited one has a single discount
          const discountField = isEdit ? 'total_discount_amount' : 'extra_discount';
          return (
            <Form>
              {user && (
                <UserInfo
                  user={user}
                  isLoading={isLoadingUser}
                  {...(user?.accounts?.find((i) => i.id === values.account_id)?.id
                    ? {
                        secondaryCard: (
                          <>
                            <Typography variant="h6" component={'div'}>
                              Day: {user?.accounts?.find((i) => i.id === values.account_id)?.id}
                            </Typography>
                            <Typography variant="h6" component={'div'}>
                              Usage:{' '}
                              {convertByteToInt(
                                user?.accounts?.find((i) => i.id === values.account_id)
                                  ?.used_traffic
                              ).toFixed(1)}{' '}
                              GB
                            </Typography>
                            <Typography variant="h6" component={'div'}>
                              Email:{' '}
                              {user?.accounts?.find((i) => i.id === values.account_id)?.email}
                            </Typography>
                          </>
                        )
                      }
                    : {})}
                ></UserInfo>
              )}
              <Grid container spacing={2} rowSpacing={2} justifyContent={'center'}>
                {!user && (
                  <>
                    <Grid item xs={12}>
                      <UserSelect
                        name="user_id"
                        label="Users"
                        onBlur={handleBlurUserId}
                        onChange={() => {
                          setFieldValue('account_id', null);
                        }}
                      />
                    </Grid>
                  </>
                )}
                <Grid item xs={12}>
                  <OrderInfo orders={orders} user={user} balance={balance} />
                </Grid>

                {!isEdit && (
                  <Grid item xs={12}>
                    <Autocomplete
                      label={'Select Account'}
                      name="account_id"
                      options={user?.accounts || accounts}
                      getOptionLabel={(option) =>
                        `ID: ${option.id}  Usage: ${convertByteToInt(option.used_traffic).toFixed(
                          1
                        )}/${convertByteToInt(option.data_limit).toFixed(
                          1
                        )} - Until ${getDayPersian(option.expired_at)}`
                      }
                      renderOption={(
                        props,
                        {
                          id,
                          full_name,
                          data_limit,
                          expired_at,
                          used_traffic,
                          email,
                          uuid,
                          enable,
                          service_title
                        }
                      ) => (
                        <Fragment key={id}>
                          <li {...props}>
                            <Grid container>
                              <Grid item sx={{ display: 'flex', width: 50 }}>
                                <Avatar {...stringAvatar(full_name || 'No Name')} />
                              </Grid>
                              <Grid
                                item
                                sx={{ width: 'calc(100% - 50px)', wordWrap: 'break-word' }}
                              >
                                {full_name && (
                                  <Typography
                                    variant="body1"
                                    display={'flex'}
                                    component={'div'}
                                    alignItems={'center'}
                                    gutterBottom
                                  >
                                    {enable ? (
                                      <TaskAlt color="primary" />
                                    ) : (
                                      <NotInterested color="error" />
                                    )}
                                    {full_name}{' '}
                                  </Typography>
                                )}
                                <Grid container>
                                  <Grid item xs={6} md={4}>
                                    <Grid container spacing={1} alignItems={'stretch'}>
                                      <Grid item>
                                        <Fingerprint color="primary" />
                                      </Grid>
                                      <Grid item>{id}</Grid>
                                    </Grid>
                                  </Grid>
                                  <Grid item xs={6} md={4}>
                                    <Grid container spacing={1} alignItems={'stretch'}>
                                      <Grid item>
                                        <DataUsage color="primary" />
                                      </Grid>
                                      <Grid item>
                                        {convertByteToInt(used_traffic).toFixed(1)}/
                                        {convertByteToInt(data_limit).toFixed(1)} GB
                                      </Grid>
                                    </Grid>
                                  </Grid>
                                  <Grid xs={6} md={4}>
                                    <Grid container spacing={1} alignItems={'stretch'}>
                                      <Grid item>
                                        <AvTimer color="primary" />
                                      </Grid>
                                      <Grid item>{getDayPersian(expired_at)}</Grid>
                                    </Grid>
                                  </Grid>
                                  <Grid xs={6} md={4}>
                                    <Grid container spacing={1} alignItems={'stretch'}>
                                      <Grid item>
                                        <AttachEmail color="primary" />
                                      </Grid>
                                      <Grid item>{email}</Grid>
                                      <Grid item>{`/ ${service_title}`}</Grid>
                                    </Grid>
                                  </Grid>
                                  <Grid xs={12}>
                                    <Grid container spacing={1} alignItems={'stretch'}>
                                      <Grid item>
                                        <AttachEmail color="primary" />
                                      </Grid>
                                      <Grid item>{uuid}</Grid>
                                    </Grid>
                                  </Grid>
                                </Grid>
                              </Grid>
                            </Grid>
                          </li>

                          <Divider />
                        </Fragment>
                      )}
                      disabled={!values.user_id}
                    />
                  </Grid>
                )}

                {values.service_id ? (
                  <></>
                ) : (
                  <Grid item xs={12} md={6}>
                    <TextField name="ip_limit" label="IP Limit" />
                  </Grid>
                )}
                <Grid item xs={12} md={values.service_id ? 12 : 6}>
                  <Select
                    label={'Status'}
                    name="status"
                    options={isEdit ? GLOBAL.statusOrderUnpaid : GLOBAL.statusOrderCreate}
                  />
                </Grid>
                <Grid item xs={12}>
                  <ServicesSelect
                    label={'Service'}
                    name="service_id"
                    onChange={(service) => {
                      if (service) {
                        Object.entries(planValues(service, initial)).forEach(([name, value]) =>
                          setFieldValue(name, value)
                        );
                      }
                    }}
                    onClear={() => {
                      setFieldValue('duration', 0);
                      setFieldValue('data_limit', 0);
                      setFieldValue('total', 0);
                      setFieldValue('total_discount_amount', 0);
                      setFieldValue('extra_discount', 0);
                      setFieldValue('dis', 0);
                    }}
                  />
                </Grid>
                {!isEdit && (
                  <>
                    <Grid item xs={3}>
                      <TextField
                        label={'Discoount percent'}
                        type="number"
                        name="dis"
                        InputProps={{
                          endAdornment: <InputAdornment position="end">%</InputAdornment>
                        }}
                      />
                    </Grid>
                    <Grid item xs={9}>
                      <ExtraField
                        label={'Extera discount amount'}
                        price
                        name="extra_discount"
                        InputProps={{
                          endAdornment: (
                            <InputAdornment position="end">
                              <IconButton onClick={() => setFieldValue('extra_discount', 0)}>
                                <Close />
                              </IconButton>
                            </InputAdornment>
                          )
                        }}
                      />
                    </Grid>
                  </>
                )}
                {isEdit && values.service_id && (
                  <Grid item xs={12}>
                    <TextField label={'Discount'} price name="total_discount_amount" />
                  </Grid>
                )}
                {isEdit && (
                  <Grid item xs={12}>
                    <Alert severity="info">
                      Saving takes no money. Use &quot;Take payment&quot; in the list to pay it.
                    </Alert>
                  </Grid>
                )}
                {missing > 0 && (isEdit || values.status === 'PAID') && (
                  <Grid item xs={12}>
                    <Box display={'flex'} alignItems={'center'} justifyContent={'flex-start'}>
                      {!isEdit && (
                        <CheckBox name="is_debt" label={`Do you want negative User balance ?`} />
                      )}
                      <Typography component={'div'} variant="body2" color={'error'}>
                        The balance is {separateNum(missing)} short
                      </Typography>
                      <Button
                        sx={{ ml: 1 }}
                        onClick={() => {
                          setFieldValue('is_debt', false);
                          setFieldValue(
                            discountField,
                            (+values[discountField] || 0) + Math.min(missing, price)
                          );
                        }}
                        size="small"
                        color={'primary'}
                      >
                        Add to Discount
                      </Button>
                    </Box>
                  </Grid>
                )}

                {values.service_id ? (
                  <Grid item xs={12}>
                    <Box textAlign={'left'} m={1}>
                      <Alert severity="info">
                        <AlertTitle>Info</AlertTitle>
                        <Typography fontWeight={800} component={'span'}>
                          DataUsage:
                        </Typography>{' '}
                        <Typography component={'span'}>
                          {convertByteToInt(values.data_limit).toFixed(1)}GB
                        </Typography>
                        <br />
                        <Typography fontWeight={800} component={'span'}>
                          Price:
                        </Typography>{' '}
                        <Typography component={'span'}>
                          {separateNum(values.total - values.total_discount_amount)}
                        </Typography>
                        <br />
                        <Typography fontWeight={800} component={'span'}>
                          Total Price:
                        </Typography>{' '}
                        <Typography component={'span'}>{separateNum(price)}</Typography>
                        <br />
                        <Typography fontWeight={800} component={'span'}>
                          Duration:
                        </Typography>{' '}
                        <Typography component={'span'}>{values.duration}</Typography>
                        <br />
                        <Typography fontWeight={800} component={'span'}>
                          Until:
                        </Typography>{' '}
                        <Typography component={'span'}>
                          {getDayPersian(getExpireTime(values.duration))}
                        </Typography>
                      </Alert>
                    </Box>
                  </Grid>
                ) : (
                  <>
                    <Grid item xs={9}>
                      <TextField label={'Total'} price name="total" />
                    </Grid>
                    <Grid item xs={3}>
                      <TextField label={'Total Discount'} name="total_discount_amount" />
                    </Grid>
                    <Grid item xs={12}>
                      <Durations />
                    </Grid>
                    <Grid item xs={12}>
                      <DataLimit />
                    </Grid>
                  </>
                )}
              </Grid>
              <DialogActions>
                <Button
                  autoFocus
                  variant={'outlined'}
                  type="submit"
                  isLoading={postDataLoading}
                  color="primary"
                >
                  Submit
                </Button>
                <Button
                  variant={'outlined'}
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
    </>
  );
};

export default memo(AddEdit);
