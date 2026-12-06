import { Fragment, memo, useEffect, useRef, useState } from 'react';
import CustomGrid from 'components/grid_data';
import { Box } from '@mui/system';
import { Chip, Divider, Stack, Typography } from '@mui/material';
import columns from './columns';
import HttpService from 'components/httpService';
import AddEdit from './add_edit';
import CustomDrawer from 'components/drawer';
import { Form, Formik } from 'formik';
import api from 'components/httpService/api';
import { Danger } from '../components/alert';
import Http from 'components/httpService/Http';
import { convertByteToInt } from 'utils';
import { Add } from '@mui/icons-material';
import Button from 'components/button';
import UserSelect from 'pages/components/select/users';
import { useSearchParams } from 'react-router-dom';
import Grid from 'components/grid';
import GLOBAL from 'components/variables';
import Select from 'components/formik/select';
import Autocomplete from 'components/formik/autocomplete';
import DatePicker from 'components/formik/date_picker';
import dayjs from 'dayjs';
import usePaymentAccounts from 'hooks/usePaymentAccounts';
import { formatPaymentAccountLabel } from './add_edit/discountUtils';

const pageName = 'Payments';

const VERIFY_FILTER_OPTIONS = [
  { id: '', name: 'All' },
  { id: 'true', name: 'Verified' },
  { id: 'false', name: 'Unverified' }
];

const INITIAL_FILTERS = {
  method: null,
  status: null,
  verify: '',
  payment_account_id: null,
  user_id: null,
  start_date: null,
  end_date: null
};

const normalizeFilters = (values) => {
  const params = {};
  if (values.method) params.method = values.method;
  if (values.status) params.status = values.status;
  if (values.verify === 'true') params.verify = true;
  if (values.verify === 'false') params.verify = false;
  if (values.payment_account_id) params.payment_account_id = values.payment_account_id;
  if (values.user_id) params.user_id = values.user_id;
  if (values.start_date && dayjs(values.start_date).isValid()) {
    params.start_date = dayjs(values.start_date).startOf('day').toISOString();
  }
  if (values.end_date && dayjs(values.end_date).isValid()) {
    params.end_date = dayjs(values.end_date).endOf('day').toISOString();
  }
  return params;
};

const Payments = () => {
  const createRef = useRef();
  const gridRef = useRef();
  const filterRef = useRef();
  const deleteRef = useRef();

  let [searchParams] = useSearchParams();

  const [item, setItem] = useState({});
  const [activeFilters, setActiveFilters] = useState({});
  const [isLoadingDelete, setIsLoadingDelete] = useState(false);
  const {
    paymentAccounts,
    isLoading: isLoadingPaymentAccounts,
    getPaymentAccounts
  } = usePaymentAccounts();

  useEffect(() => {
    getPaymentAccounts();
    return () => {};
  }, []);

  const handleAlert = ({ row }, nameRef) => {
    setItem(row);
    nameRef.current.open();
  };

  const handleEdit = ({ row }) => {
    createRef.current.changeStatus();
    setItem({ ...row, data_limit: convertByteToInt(row.data_limit) });
  };

  const handleToggleVerify = ({ row }) => {
    HttpService()
      .patch(`${api.payments}/${row.id}/verify`, { verify: !row.verify })
      .then((res) => {
        Http.success(res);
        gridRef.current.editRow(res.data);
      })
      .catch((err) => {
        Http.error(err);
      });
  };

  const createRow = (data) => {
    gridRef.current.createRow(data);
    setItem({});
  };

  const editRow = (data) => {
    gridRef.current.editRow(data);
    setItem({});
  };

  const handleDelete = () => {
    setIsLoadingDelete(true);
    HttpService()
      .delete(`${api.payments}/${item?.id}`)
      .then(() => {
        gridRef.current.deleteRow(item);
        deleteRef.current.close();
      })
      .catch((err) => {
        Http.error(err);
      })
      .finally(() => {
        setIsLoadingDelete(false);
      });
  };

  return (
    <>
      <Formik
        initialValues={INITIAL_FILTERS}
        onSubmit={(values) => {
          const normalized = normalizeFilters(values);
          setActiveFilters(normalized);
          gridRef.current.filters(normalized);
          filterRef.current.onChange();
        }}
      >
        {({ resetForm }) => (
          <CustomDrawer ref={filterRef}>
            <Form>
              <Stack spacing={1.5} paddingLeft={1} mb={2}>
                <Select name="method" label="Method" options={GLOBAL.methods} />
                <Select name="verify" label="Verification" options={VERIFY_FILTER_OPTIONS} />
                <Autocomplete
                  name="payment_account_id"
                  label="Payment Account"
                  options={paymentAccounts}
                  isLoading={isLoadingPaymentAccounts}
                  getOptionLabel={(option) => formatPaymentAccountLabel(option)}
                  renderOption={(optionProps, option) => (
                    <Fragment key={option.id}>
                      <li {...optionProps}>
                        <Box>{formatPaymentAccountLabel(option)}</Box>
                      </li>
                      <Divider />
                    </Fragment>
                  )}
                />
                <UserSelect name="user_id" label="Users" />
                <DatePicker name="start_date" label="Paid From" />
                <DatePicker name="end_date" label="Paid To" />
              </Stack>
              <Grid container spacing={1}>
                <Grid item xs={8}>
                  <Button fullWidth type="submit">
                    Search
                  </Button>
                </Grid>
                <Grid item xs={4}>
                  <Button
                    fullWidth
                    color="error"
                    type="button"
                    onClick={() => {
                      resetForm();
                      setActiveFilters({});
                      gridRef.current.filters({});
                      filterRef.current.onChange();
                    }}
                  >
                    Reset
                  </Button>
                </Grid>
              </Grid>
            </Form>
          </CustomDrawer>
        )}
      </Formik>
      <Danger
        refrence={deleteRef}
        onDelete={handleDelete}
        onDeleteLoading={isLoadingDelete}
        title={`Are you sure you want to delete "${item?.user?.full_name ?? 'No Name'}"?`}
      />

      <AddEdit
        pageName={pageName}
        refrence={createRef}
        initial={item}
        createRow={createRow}
        editRow={editRow}
      />
      <>
        <Typography variant="h4" gutterBottom>
          {pageName}
        </Typography>
        <Box display="flex" alignItems="center" flexWrap="wrap" gap={1} mb={1}>
          <Button
            onClick={() => {
              createRef.current.changeStatus();
              setItem({});
            }}
            icon={<Add />}
          >
            New Payment / Order
          </Button>
          {Object.keys(activeFilters).length > 0 && (
            <>
              {activeFilters.method && (
                <Chip size="small" label={`Method: ${activeFilters.method}`} color="primary" />
              )}
              {activeFilters.verify !== undefined && (
                <Chip
                  size="small"
                  label={`Verification: ${activeFilters.verify ? 'Verified' : 'Unverified'}`}
                  color="primary"
                />
              )}
              {activeFilters.payment_account_id && (
                <Chip
                  size="small"
                  label={`Account #${activeFilters.payment_account_id}`}
                  color="primary"
                />
              )}
              {activeFilters.user_id && (
                <Chip size="small" label={`User #${activeFilters.user_id}`} color="primary" />
              )}
              {activeFilters.start_date && (
                <Chip
                  size="small"
                  label={`From: ${activeFilters.start_date.slice(0, 10)}`}
                  color="primary"
                />
              )}
              {activeFilters.end_date && (
                <Chip
                  size="small"
                  label={`To: ${activeFilters.end_date.slice(0, 10)}`}
                  color="primary"
                />
              )}
              <Chip
                size="small"
                variant="outlined"
                color="error"
                label="Clear filters"
                onClick={() => {
                  setActiveFilters({});
                  gridRef.current.filters({});
                }}
              />
            </>
          )}
        </Box>

        <CustomGrid
          tabsName="status"
          tabs={[{ name: 'All', id: null }, ...GLOBAL.statusPayment]}
          name="payments"
          url={api.payments}
          refrence={gridRef}
          columns={columns}
          propsFilter={{
            user_id: searchParams.get('userId')
          }}
          moreActions={[
            {
              onClick: handleToggleVerify,
              icon: 'verified',
              color: 'success',
              name: 'Toggle Verify'
            },
            {
              onClick: handleEdit,
              icon: 'edit',
              color: 'primary',
              name: 'Edit'
            },
            {
              onClick: (data) => handleAlert(data, deleteRef),
              icon: 'delete',
              color: 'red',
              name: 'Delete'
            }
          ]}
          paginateServ={true}
          showFilter={() => filterRef.current.onChange()}
          defaultSort={{ value: 'modified', ASC: false }}
          sortItem={[
            { id: 'created', name: 'Created' },
            { id: 'modified', name: 'Modified' },
            { id: 'total', name: 'Total' },
            { id: 'status', name: 'Status' }
          ]}
        />
      </>
    </>
  );
};

export default memo(Payments);
