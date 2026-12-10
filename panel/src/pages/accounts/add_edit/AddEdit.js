import { AllInclusiveOutlined } from '@mui/icons-material';
import { Box, DialogActions, Grid, Typography } from '@mui/material';
import { styled } from '@mui/material/styles';
import Button from 'components/button';
import Chip from 'components/chip';
import SelectBadge from 'components/formik/badge';
import Date from 'components/formik/date_picker';
import Select from 'components/formik/select';
import Slider from 'components/formik/slider';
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
import { convertToByte, emailGenerator, getDayPersian, getExpireTime, uuidGenerator } from 'utils';
import * as yup from 'yup';
import useHostZones from '../../../hooks/useHostZones';

const Input = styled(TextField)`
  width: 75px;
`;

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

const editWarning = "Changing this breaks the customer's current subscription link";

function valueLabelFormat(value) {
  return `${value} GB`;
}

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
        ? initial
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
  const currentExpiry = dayjs(initial?.expired_at);
  const extendsCurrent = isEdit && currentExpiry.isValid() && currentExpiry.isAfter(now);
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
        const jalaliExpiry = expiry.isValid()
          ? getDayPersian(expiry.format('YYYY-MM-D HH:mm'))
          : null;

        return (
          // noValidate: yup owns the messages, not the browser's native bubbles.
          <Form noValidate>
            {!!values.user_id && (
              <UserInfo user={user} isLoading={isLoading}>
                <Box display={'flex'} alignItems={'center'}>
                  <Typography variant="h6" component={'div'}>
                    {jalaliExpiry
                      ? `Expires: ${jalaliExpiry} (${expiry.format('YYYY-MM-DD')})`
                      : 'Expires: never'}
                  </Typography>
                  {!jalaliExpiry && <AllInclusiveOutlined fontSize="large" sx={{ ml: 1 }} />}
                </Box>
              </UserInfo>
            )}
            <Grid container spacing={2} justifyContent={'center'}>
              {!initial?.user_id ? (
                <Grid item xs={12}>
                  <UserSelect name="user_id" label="Users" />
                </Grid>
              ) : null}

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
              <Grid item xs={12}>
                <SelectBadge
                  label={'Status'}
                  name="enable"
                  options={[
                    { id: true, name: 'Enable' },
                    { id: false, name: 'Disable' }
                  ]}
                />
              </Grid>
              <Grid item xs={12}>
                <TextField
                  name="uuid"
                  label="UUID"
                  required
                  helperText={isEdit ? editWarning : undefined}
                />
              </Grid>
              <Grid item xs={12}>
                <TextField name="user_title" label="User Title" />
              </Grid>
              <Grid item xs={12}>
                <TextField name="service_title" label="Service Title" />
              </Grid>
              <Grid item xs={12}>
                <TextField
                  name="ip_limit"
                  label="IP Limit"
                  required
                  helperText="0 = unlimited"
                  inputProps={{ type: 'number', min: 0, step: 1 }}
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
              <Grid item xs={12}>
                <Grid container spacing={2} alignItems="center">
                  <Grid item>
                    <Input
                      fullWidth={false}
                      size="small"
                      name={'data_limit'}
                      inputProps={{
                        step: 1,
                        min: 0,
                        max: 500,
                        type: 'number',
                        'aria-label': 'Data limit (GB)'
                      }}
                    />
                  </Grid>
                  <Grid item xs>
                    <Slider
                      name={'data_limit'}
                      label="Data limit (GB, 0 = unlimited)"
                      min={0}
                      max={500}
                      step={1}
                      getAriaValueText={valueLabelFormat}
                      valueLabelFormat={valueLabelFormat}
                      valueLabelDisplay="auto"
                    />
                  </Grid>
                </Grid>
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
                        label={name}
                        aria-pressed={active}
                        variant={active ? 'filled' : 'outlined'}
                        onClick={() => setFieldValue('expired_at', target)}
                      />
                    );
                  })}
                </Box>
                {extendsCurrent && (
                  <Typography variant="caption" color="text.secondary" component="p">
                    Presets add time to the current expiry date.
                  </Typography>
                )}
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
