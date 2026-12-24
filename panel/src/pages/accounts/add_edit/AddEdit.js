import { ExpandMore } from '@mui/icons-material';
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Box,
  DialogActions,
  Grid,
  InputAdornment,
  Typography
} from '@mui/material';
import Button from 'components/button';
import Chip from 'components/chip';
import Date from 'components/formik/date_picker';
import Select from 'components/formik/select';
import Switch from 'components/formik/switch';
import TextField from 'components/formik/textfield';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';
import config from 'config';
import dayjs from 'dayjs';
import { Form, Formik } from 'formik';
import useUsers from 'hooks/useUsers';
import UserSelect from 'pages/components/select/users';
import UserInfo from 'pages/components/user_info';
import { memo, useEffect, useMemo, useState } from 'react';
import {
  convertToByte,
  emailGenerator,
  getDayPersian,
  getExpireTime,
  parseServerTime,
  uuidGenerator
} from 'utils';
import * as yup from 'yup';
import useHostZones from '../../../hooks/useHostZones';

const validationSchema = yup.object({
  user_id: yup.number().typeError('Choose a user').required('Choose a user'),
  uuid: yup.string().required('UUID is required'),
  email: yup.string().required('Client ID is required'),
  expired_at: yup.string().required('Choose an expiry date'),
  host_zone_id: yup.number().typeError('Choose a host zone').required('Choose a host zone'),
  ip_limit: yup
    .number()
    .typeError('Enter a whole number, 0 for unlimited')
    .integer('Enter a whole number, 0 for unlimited')
    .min(0, "IP limit can't be negative")
    .required('Enter an IP limit, 0 for unlimited'),
  data_limit: yup.number().typeError('Enter a number of GB').min(0, "Data limit can't be negative")
});

const initialForm = {
  enable: true,
  data_limit: 0,
  ip_limit: 0,
  host_zone_id: '',
  user_id: '',
  user_title: '',
  service_title: ''
};

const presets = [
  { day: 1, name: '1 Day' },
  { day: 3, name: '3 Days' },
  { day: 7, name: '7 Days' },
  { day: 30, name: '1 Month' },
  { day: 60, name: '2 Months' },
  { day: 90, name: '3 Months' },
  { day: 180, name: '6 Months' }
];

const dataPresets = [10, 30, 50, 100];

const editWarning = "Changing this breaks the customer's current subscription link";

const sectionTitle = (text) => (
  <Grid item xs={12}>
    <Typography variant="overline" color="text.secondary" component="div">
      {text}
    </Typography>
  </Grid>
);

const AddEdit = (props) => {
  const { refrence, initial, createRow, editRow } = props;
  const [postDataLoading, setPostDataLoading] = useState(false);
  const { getUser, user, isLoading } = useUsers();
  const { getHostZones, hostZones, isLoading: isLoadingHostZones } = useHostZones();
  const isEdit = !!initial?.id;

  // New records get fresh ids and a default expiry computed when the form opens, not at module load.
  const initialValues = useMemo(
    () =>
      isEdit
        ? { ...initial, expired_at: parseServerTime(initial.expired_at) }
        : {
            ...initialForm,
            ...initial,
            uuid: uuidGenerator(),
            email: emailGenerator(),
            expired_at: getExpireTime(config.defaultExpireAt || 30)
          },
    [initial, isEdit]
  );

  // Presets extend a still-running subscription from its current expiry, so remaining days aren't lost.
  const now = dayjs();
  const currentExpiry = parseServerTime(initial?.expired_at);
  const extendsCurrent = isEdit && !!currentExpiry?.isAfter(now);
  const presetBase = extendsCurrent ? currentExpiry : now;

  useEffect(() => {
    getHostZones();
  }, [getHostZones]);

  useEffect(() => {
    if (initial?.user_id) getUser(initial.user_id);
  }, [getUser, initial?.user_id]);

  const handleCreate = (values) => {
    setPostDataLoading(true);
    HttpService()
      .post(api.accounts, {
        ...values,
        data_limit: convertToByte(values.data_limit)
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
      .put(`${api.accounts}/${initial?.id}`, {
        ...values,
        data_limit: convertToByte(values.data_limit)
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

  return (
    <Formik
      enableReinitialize
      initialValues={initialValues}
      validationSchema={validationSchema}
      onSubmit={(values) => {
        isEdit ? handleEdit(values) : handleCreate(values);
      }}
    >
      {({ values, setFieldValue }) => {
        const expiry = dayjs(values.expired_at);
        const jalaliExpiry = expiry.isValid() ? getDayPersian(expiry.toISOString()) : null;
        const daysLeft = expiry.diff(dayjs(), 'day');
        const expiryCaption = !expiry.isValid()
          ? 'Never'
          : daysLeft < 0
            ? 'Expired'
            : `Expires in ${daysLeft} days · ${jalaliExpiry} (${expiry.format('YYYY-MM-DD')})`;

        return (
          // noValidate: yup owns the messages, not the browser's native bubbles.
          <Form noValidate>
            {!!values.user_id && <UserInfo user={user} isLoading={isLoading} />}
            <Grid container spacing={2} justifyContent={'center'}>
              <Grid item xs={12}>
                <Switch name="enable" label="Active" />
              </Grid>
              {!initial?.user_id ? (
                <Grid item xs={12}>
                  <UserSelect name="user_id" label="Customer" />
                </Grid>
              ) : null}

              {sectionTitle('Plan')}
              <Grid item xs={12}>
                <TextField
                  name="data_limit"
                  label="Data limit"
                  type="number"
                  helperText="0 = unlimited"
                  inputProps={{ min: 0, step: 1 }}
                  InputProps={{
                    endAdornment: <InputAdornment position="end">GB</InputAdornment>
                  }}
                />
                <Box display="flex" flexWrap="wrap">
                  {dataPresets.map((gb) => (
                    <Chip
                      key={gb}
                      label={`${gb} GB`}
                      aria-pressed={Number(values.data_limit) === gb}
                      variant={Number(values.data_limit) === gb ? 'filled' : 'outlined'}
                      onClick={() => setFieldValue('data_limit', gb)}
                    />
                  ))}
                  <Chip
                    label="Unlimited"
                    aria-pressed={Number(values.data_limit) === 0}
                    variant={Number(values.data_limit) === 0 ? 'filled' : 'outlined'}
                    onClick={() => setFieldValue('data_limit', 0)}
                  />
                </Box>
              </Grid>
              <Grid item xs={12}>
                <Date
                  name="expired_at"
                  label="Expiry date"
                  slotProps={{ textField: { required: true } }}
                />
                <Box display="flex" flexWrap="wrap">
                  {presets.map(({ name, day }) => {
                    const target = presetBase.add(day, 'day');
                    const active = expiry.isValid() && expiry.isSame(target, 'day');
                    return (
                      <Chip
                        key={day}
                        label={extendsCurrent ? `+${name}` : name}
                        aria-pressed={active}
                        variant={active ? 'filled' : 'outlined'}
                        onClick={() => setFieldValue('expired_at', target)}
                      />
                    );
                  })}
                </Box>
                <Typography variant="caption" color="text.secondary" component="p">
                  {expiryCaption}
                </Typography>
              </Grid>
              <Grid item xs={12}>
                <Box display="flex" alignItems="flex-start">
                  <Box flex={1}>
                    <TextField
                      name="ip_limit"
                      label="IP Limit"
                      required
                      helperText="0 = unlimited"
                      inputProps={{ type: 'number', min: 0, step: 1 }}
                    />
                  </Box>
                  <Chip
                    label="Unlimited"
                    aria-pressed={Number(values.ip_limit) === 0}
                    variant={Number(values.ip_limit) === 0 ? 'filled' : 'outlined'}
                    onClick={() => setFieldValue('ip_limit', 0)}
                  />
                </Box>
              </Grid>
              <Grid item xs={12}>
                <Select
                  name="host_zone_id"
                  label="Host Zone"
                  labelName={'name'}
                  options={hostZones}
                  isLoading={isLoadingHostZones}
                  required
                />
              </Grid>

              {sectionTitle('Labels')}
              <Grid item xs={12} sm={6}>
                <TextField name="user_title" label="User Title" />
              </Grid>
              <Grid item xs={12} sm={6}>
                <TextField name="service_title" label="Service Title" />
              </Grid>

              <Grid item xs={12}>
                <Accordion defaultExpanded={!isEdit} disableGutters variant="outlined">
                  <AccordionSummary expandIcon={<ExpandMore />}>
                    <Typography variant="overline" color="text.secondary">
                      Advanced: connection IDs
                    </Typography>
                  </AccordionSummary>
                  <AccordionDetails>
                    <Grid container spacing={2}>
                      <Grid item xs={12}>
                        <TextField
                          name="uuid"
                          label="UUID"
                          required
                          helperText={isEdit ? editWarning : undefined}
                        />
                      </Grid>
                      <Grid item xs={12}>
                        <TextField
                          name="email"
                          label="Client ID (email)"
                          required
                          helperText={isEdit ? editWarning : undefined}
                        />
                      </Grid>
                    </Grid>
                  </AccordionDetails>
                </Accordion>
              </Grid>
            </Grid>

            <DialogActions>
              <Button
                variant={'text'}
                color="inherit"
                onClick={() => refrence.current.changeStatus()}
              >
                Cancel
              </Button>
              <Button type="submit" isLoading={postDataLoading} color="primary">
                {isEdit ? 'Save changes' : 'Create account'}
              </Button>
            </DialogActions>
          </Form>
        );
      }}
    </Formik>
  );
};

export default memo(AddEdit);
