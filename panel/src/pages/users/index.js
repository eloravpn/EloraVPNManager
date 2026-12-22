import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import CustomGrid from 'components/grid_data';
import { Box } from '@mui/system';
import { Chip as MuiChip, Stack, Typography } from '@mui/material';
import columns from './columns';
import HttpService from 'components/httpService';
import AddEdit from './add_edit';
import CustomDrawer from 'components/drawer';
import { Form, Formik } from 'formik';
import api from 'components/httpService/api';
import { Danger } from '../components/alert';
import Http from 'components/httpService/Http';
import { convertByteToInt, emailGenerator, getExpireTime, uuidGenerator } from 'utils';
import Button from 'components/button';
import { Add } from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';
import SelectBadge from 'components/formik/badge';
import Grid from 'components/grid';
import GLOBAL from 'components/variables';
import AddEditAccount from 'pages/accounts/add_edit';
import NewOrder from 'pages/orders/add_edit';
import config from 'config';
import AddEditNotification from 'pages/notifications/add_edit';
import TextField from 'components/formik/textfield';
import DatePicker from 'components/formik/date_picker';
import UserSelect from 'pages/components/select/users';
import SEGMENTS from './segments';
import dayjs from 'dayjs';
import { separateNum } from 'utils';

const pageName = 'Users';

const yesNoAll = [
  { id: null, name: 'All' },
  { id: 1, name: 'Yes' },
  { id: 0, name: 'No' }
];

const EMPTY_FILTERS = {
  enable: null,
  banned: null,
  has_referrer: null,
  referral_user_id: null,
  balance_min: '',
  balance_max: '',
  created_from: null,
  created_to: null
};

// Drawer values -> API params (null drops the param).
const toParams = (values) => ({
  enable: values.enable ?? null,
  banned: values.banned ?? null,
  has_referrer: values.has_referrer ?? null,
  referral_user_id: values.referral_user_id || null,
  balance_min: values.balance_min === '' || values.balance_min == null ? null : values.balance_min,
  balance_max: values.balance_max === '' || values.balance_max == null ? null : values.balance_max,
  created_from: values.created_from
    ? dayjs(values.created_from).startOf('day').toISOString()
    : null,
  created_to: values.created_to ? dayjs(values.created_to).endOf('day').toISOString() : null
});

const describeFilters = (values) => {
  const chips = [];
  const yn = (v) => (v === 1 ? 'Yes' : 'No');
  if (values.enable != null)
    chips.push({ key: 'enable', label: `Status: ${values.enable === 1 ? 'Enabled' : 'Disabled'}` });
  if (values.banned != null) chips.push({ key: 'banned', label: `Banned: ${yn(values.banned)}` });
  if (values.has_referrer != null)
    chips.push({ key: 'has_referrer', label: `Was invited: ${yn(values.has_referrer)}` });
  if (values.referral_user_id)
    chips.push({ key: 'referral_user_id', label: `Invited by #${values.referral_user_id}` });
  if (values.balance_min !== '' && values.balance_min != null)
    chips.push({ key: 'balance_min', label: `Balance ≥ ${separateNum(values.balance_min)}` });
  if (values.balance_max !== '' && values.balance_max != null)
    chips.push({ key: 'balance_max', label: `Balance ≤ ${separateNum(values.balance_max)}` });
  if (values.created_from)
    chips.push({
      key: 'created_from',
      label: `Joined from ${dayjs(values.created_from).format('YYYY-MM-DD')}`
    });
  if (values.created_to)
    chips.push({
      key: 'created_to',
      label: `Joined to ${dayjs(values.created_to).format('YYYY-MM-DD')}`
    });
  return chips;
};

const Users = () => {
  const navigate = useNavigate();

  const createRef = useRef();
  const addNotificationRef = useRef();
  const gridRef = useRef();
  const filterRef = useRef();
  const deleteRef = useRef();
  const createAccountRef = useRef();
  const orderRef = useRef();

  const [data] = useState([]);
  const [item, setItem] = useState([]);
  const [isLoadingDelete, setIsLoadingDelete] = useState(false);
  const [segmentCounts, setSegmentCounts] = useState(null);
  const [drawerFilters, setDrawerFilters] = useState(EMPTY_FILTERS);

  const loadSegmentCounts = useCallback(() => {
    HttpService()
      .get(`${api.users}/segments`)
      .then(({ data }) => setSegmentCounts(data))
      .catch(() => setSegmentCounts(null));
  }, []);

  useEffect(() => {
    loadSegmentCounts();
  }, [loadSegmentCounts]);

  const tabs = useMemo(
    () =>
      SEGMENTS.map(({ id, name }) => ({
        id,
        name: (
          <Stack component="span" direction="row" alignItems="center" spacing={0.75}>
            <span>{name}</span>
            {segmentCounts && (
              <Typography
                component="span"
                variant="caption"
                sx={{
                  px: 0.75,
                  borderRadius: 1,
                  bgcolor: 'action.hover',
                  color: 'text.secondary',
                  fontVariantNumeric: 'tabular-nums',
                  lineHeight: 1.6
                }}
              >
                {separateNum(segmentCounts[id] ?? 0, ',', '')}
              </Typography>
            )}
          </Stack>
        )
      })),
    [segmentCounts]
  );

  const applyDrawerFilters = (values) => {
    setDrawerFilters(values);
    gridRef.current.mergeFilters(toParams(values));
  };

  const activeFilterChips = describeFilters(drawerFilters);

  const handleAlert = ({ row }, nameRef) => {
    setItem(row);
    nameRef.current.open();
  };

  const handleEdit = ({ row }) => {
    createRef.current.changeStatus();
    setItem({ ...row, data_limit: convertByteToInt(row.data_limit) });
  };

  const createRow = (data) => {
    gridRef.current.createRow(data);
    setItem({});
    loadSegmentCounts();
  };

  const editRow = (data) => {
    gridRef.current.editRow(data);
    setItem({});
    loadSegmentCounts();
  };

  const handleDelete = () => {
    setIsLoadingDelete(true);
    HttpService()
      .delete(`${api.users}/${item?.id}`)
      .then(() => {
        gridRef.current.deleteRow(item);
        deleteRef.current.close();
        loadSegmentCounts();
      })
      .catch((err) => {
        Http.error(err);
      })
      .finally(() => {
        setIsLoadingDelete(false);
      });
  };

  const handleAccAccount = ({ row }) => {
    setItem({
      user_id: row.id,
      email: emailGenerator(),
      uuid: uuidGenerator(),
      enable: true,
      data_limit: 0,
      expired_at: getExpireTime(30)
    });
    createAccountRef.current.changeStatus();
  };
  const handleNewOrder = ({ row }) => {
    setItem({ user_id: row.id });
    orderRef.current.changeStatus();
  };
  const handleSendNotification = ({ row }) => {
    setItem({
      user_id: row.id,
      level: 0,
      message: '',
      status: 'pending',
      account_id: '',
      type: 'general',
      engine: 'telegram',
      approve: false
    });
    addNotificationRef.current.changeStatus();
  };

  return (
    <>
      <Formik
        initialValues={drawerFilters}
        enableReinitialize
        onSubmit={(values) => {
          applyDrawerFilters(values);
          filterRef.current.onChange();
        }}
        onReset={() => applyDrawerFilters(EMPTY_FILTERS)}
      >
        <CustomDrawer ref={filterRef}>
          <Form>
            <Stack spacing={2} paddingX={1} paddingBottom={2}>
              <SelectBadge name="enable" options={GLOBAL.enableStatus} label={'Status'} />
              <SelectBadge name="banned" options={yesNoAll} label={'Banned'} />
              <SelectBadge
                name="has_referrer"
                options={yesNoAll}
                label={'Was invited by a friend'}
              />
              <Stack spacing={0.5}>
                <Typography variant="body2" color="text.secondary">
                  Invited by
                </Typography>
                <UserSelect name="referral_user_id" label="Any referrer" />
              </Stack>
              <Stack direction="row" spacing={1}>
                <TextField name="balance_min" label="Balance from" price size="small" />
                <TextField name="balance_max" label="Balance to" price size="small" />
              </Stack>
              <Stack direction="row" spacing={1}>
                <DatePicker
                  name="created_from"
                  label="Joined from"
                  slotProps={{ textField: { size: 'small' } }}
                />
                <DatePicker
                  name="created_to"
                  label="Joined to"
                  slotProps={{ textField: { size: 'small' } }}
                />
              </Stack>
            </Stack>
            <Grid container spacing={1}>
              <Grid item xs={8}>
                <Button fullWidth type={'submit'}>
                  Apply filters
                </Button>
              </Grid>
              <Grid item xs={4}>
                <Button fullWidth color="error" type={'reset'}>
                  Clear
                </Button>
              </Grid>
            </Grid>
          </Form>
        </CustomDrawer>
      </Formik>
      <Danger
        refrence={deleteRef}
        onDelete={handleDelete}
        onDeleteLoading={isLoadingDelete}
        title={`Are you sure want Delete "${item?.full_name ?? 'No Name'}" ?`}
      />

      <AddEdit
        pageName={pageName}
        refrence={createRef}
        initial={item}
        createRow={createRow}
        editRow={editRow}
      />
      <AddEditNotification
        pageName={pageName}
        refrence={addNotificationRef}
        initial={item}
        // A sent notification is not a user row; don't insert it into the grid.
        createRow={() => setItem({})}
        editRow={() => setItem({})}
      />
      <NewOrder
        refrence={orderRef}
        initial={item}
        // the balance, the total spent and the group of the customer may change
        onDone={() => {
          gridRef.current.refresh();
          loadSegmentCounts();
        }}
      />
      <AddEditAccount pageName={pageName} refrence={createAccountRef} initial={item} />
      <Box>
        <Typography variant="h4" gutterBottom>
          {pageName}
        </Typography>
        <Button
          sx={{ mb: 1 }}
          onClick={() => {
            createRef.current.changeStatus();
            setItem('');
          }}
          icon={<Add />}
        >
          Create
        </Button>
        <CustomGrid
          name="users"
          url={api.users}
          refrence={gridRef}
          data={data}
          columns={columns}
          tabsName="segment"
          tabs={tabs}
          propsFilter={{ segment: 'all', with_stats: true }}
          searchChildren={
            activeFilterChips.length > 0 && (
              <Stack direction="row" flexWrap="wrap" gap={0.5} alignItems="center">
                {activeFilterChips.map(({ key, label }) => (
                  <MuiChip
                    key={key}
                    size="small"
                    label={label}
                    onDelete={() =>
                      applyDrawerFilters({ ...drawerFilters, [key]: EMPTY_FILTERS[key] })
                    }
                  />
                ))}
                <MuiChip
                  size="small"
                  variant="outlined"
                  label="Clear all"
                  onClick={() => applyDrawerFilters(EMPTY_FILTERS)}
                />
              </Stack>
            )
          }
          moreActions={[
            {
              onClick: (data) => handleAlert(data, deleteRef),
              icon: 'delete',
              color: 'red',
              name: 'Delete'
            },
            {
              onClick: handleEdit,
              icon: 'edit',
              color: 'primary',
              name: 'Edit'
            },
            {
              onClick: ({ row }) => navigate(`/accounts?userId=${row.id}`),
              icon: 'manage_accounts',
              color: 'primary',
              name: 'Manage Accounts'
            },
            {
              onClick: ({ row }) => navigate(`/users/${row.id}/statement`),
              icon: 'receipt_long',
              color: 'primary',
              name: 'Statement'
            },
            {
              onClick: handleNewOrder,
              icon: 'add_shopping_cart',
              color: 'primary',
              name: 'New order'
            },
            {
              onClick: handleAccAccount,
              icon: 'person_add',
              color: 'primary',
              name: 'Add Account'
            },
            {
              onClick: handleSendNotification,
              icon: 'campaign',
              color: 'primary',
              name: 'Send Notification'
            }
          ]}
          paginateServ={true}
          showFilter={() => filterRef.current.onChange()}
          sortItem={[
            { id: 'created', name: 'Joined' },
            { id: 'modified', name: 'Modified' },
            { id: 'balance', name: 'Balance' },
            { id: 'invited', name: 'Invited friends' },
            { id: 'spent', name: 'Total spent' },
            { id: 'first_name', name: 'First Name' },
            { id: 'last_name', name: 'Last Name' },
            { id: 'telegram_username', name: 'Telegram Username' }
          ]}
          defaultSort={{ value: 'created', ASC: false }}
        />
      </Box>
    </>
  );
};

export default memo(Users);
