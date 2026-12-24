import { Fragment, memo, useEffect, useRef, useState } from 'react';
import CustomGrid from 'components/grid_data';
import { Box } from '@mui/system';
import { Chip, Divider, Stack } from '@mui/material';
import columns, { isConfirmed } from './columns';
import HttpService from 'components/httpService';
import { Alert, Danger } from '../components/alert';
import { ReversePayment } from '../components/correction';
import NewOrder from 'pages/orders/add_edit';
import AddEdit from './add_edit';
import CustomDrawer from 'components/drawer';
import { FilterButtons } from 'components/filter_drawer';
import PageHeader from 'components/page_header';
import { Form, Formik } from 'formik';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import { convertByteToInt } from 'utils';
import { Add } from '@mui/icons-material';
import Button from 'components/button';
import UserSelect from 'pages/components/select/users';
import { useSearchParams } from 'react-router-dom';
import GLOBAL, { enumLabel } from 'components/variables';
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

const EMPTY_FILTERS = {
  method: null,
  verify: '',
  payment_account_id: null,
  user_id: null,
  start_date: null,
  end_date: null
};

const edgeOfDay = (value, edge) =>
  value && dayjs(value).isValid() ? dayjs(value)[edge]('day').toISOString() : null;

// null drops the param; every key is here, so a cleared field leaves the grid too
export const toParams = (values) => ({
  method: values.method || null,
  verify: values.verify || null,
  payment_account_id: values.payment_account_id || null,
  user_id: values.user_id || null,
  start_date: edgeOfDay(values.start_date, 'startOf'),
  end_date: edgeOfDay(values.end_date, 'endOf')
});

const describeFilters = (values) =>
  [
    values.method && `Method: ${enumLabel(values.method)}`,
    values.verify && (values.verify === 'true' ? 'Verified' : 'Unverified'),
    values.payment_account_id && `Bank account #${values.payment_account_id}`,
    values.user_id && `Customer #${values.user_id}`,
    values.start_date && `From ${dayjs(values.start_date).format('YYYY-MM-DD')}`,
    values.end_date && `To ${dayjs(values.end_date).format('YYYY-MM-DD')}`
  ].filter(Boolean);

const Payments = () => {
  const createRef = useRef();
  const gridRef = useRef();
  const filterRef = useRef();
  const reverseRef = useRef();
  const orderRef = useRef();
  const verifyRef = useRef();
  const unverifyRef = useRef();

  let [searchParams] = useSearchParams();

  const [item, setItem] = useState({});
  // the customer of the link stays in the filter
  const [filters, setFilters] = useState({
    ...EMPTY_FILTERS,
    user_id: Number(searchParams.get('userId')) || null
  });
  const [verifyTarget, setVerifyTarget] = useState(null);
  const [isSavingVerify, setIsSavingVerify] = useState(false);
  const {
    paymentAccounts,
    isLoading: isLoadingPaymentAccounts,
    getPaymentAccounts
  } = usePaymentAccounts();

  useEffect(() => {
    getPaymentAccounts();
    return () => {};
  }, []);

  const handleEdit = ({ row }) => {
    createRef.current.changeStatus();
    setItem({ ...row, data_limit: convertByteToInt(row.data_limit) });
  };

  const askVerify = (row, ref) => {
    setVerifyTarget(row);
    ref.current.open();
  };

  const saveVerify = (verify, ref) => {
    setIsSavingVerify(true);
    HttpService()
      .patch(`${api.payments}/${verifyTarget.id}/verify`, { verify })
      .then((res) => {
        // the server keeps the first name, which may be another admin's
        if (verify) Notification.success(`Verified by ${res.data.verified_by}`);
        else Http.success(res);
        gridRef.current.editRow(res.data);
        ref.current.close();
      })
      .catch((err) => Http.error(err))
      .finally(() => setIsSavingVerify(false));
  };

  const applyFilters = (values) => {
    setFilters(values);
    gridRef.current.mergeFilters(toParams(values));
  };

  // Not the form's onReset: enableReinitialize resets the form too, right after a filter is applied.
  const clearFilters = () => applyFilters(EMPTY_FILTERS);

  const refresh = () => gridRef.current.refresh();

  const editRow = (data) => {
    gridRef.current.editRow(data);
    setItem({});
  };

  const activeFilters = describeFilters(filters);

  return (
    <>
      <Formik
        initialValues={filters}
        enableReinitialize
        onSubmit={(values) => {
          applyFilters(values);
          filterRef.current.onChange();
        }}
      >
        <CustomDrawer ref={filterRef}>
          <Form>
            <Stack spacing={2} mb={2}>
              <Select name="method" label="Method" options={GLOBAL.methods} />
              <Select name="verify" label="Verification" options={VERIFY_FILTER_OPTIONS} />
              <Autocomplete
                name="payment_account_id"
                label="Bank account"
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
              <UserSelect name="user_id" label="Customer" />
              <DatePicker name="start_date" label="Paid from" />
              <DatePicker name="end_date" label="Paid to" />
            </Stack>
            <FilterButtons onClear={clearFilters} />
          </Form>
        </CustomDrawer>
      </Formik>
      <Alert
        refrence={verifyRef}
        heading={`Verify payment #${verifyTarget?.id}`}
        title="This records your name as the one who checked that the money arrived. If another admin verified it first, their name stays. The status and the customer's balance do not change."
        onSubmit={() => saveVerify(true, verifyRef)}
        onSubmitLabel="Mark verified"
        isLoadingSubmit={isSavingVerify}
      />
      <Danger
        refrence={unverifyRef}
        title={`Remove the verification of payment #${verifyTarget?.id}? The name and time saved with it are deleted. The status and the customer's balance do not change.`}
        onDelete={() => saveVerify(false, unverifyRef)}
        onDeleteLabel="Remove verification"
        onDeleteLoading={isSavingVerify}
      />
      <ReversePayment ref={reverseRef} onDone={editRow} />

      <AddEdit pageName={pageName} refrence={createRef} initial={item} onDone={refresh} />
      <NewOrder refrence={orderRef} onDone={refresh} withPayment />
      <>
        <PageHeader title={pageName}>
          <Button variant="outlined" onClick={() => orderRef.current.changeStatus()} icon={<Add />}>
            New order with payment
          </Button>
          <Button
            onClick={() => {
              createRef.current.changeStatus();
              setItem({});
            }}
            icon={<Add />}
          >
            New payment
          </Button>
        </PageHeader>

        <CustomGrid
          tabsName="status"
          tabs={[{ name: 'All', id: null }, ...GLOBAL.statusPayment]}
          name="payments"
          url={api.payments}
          refrence={gridRef}
          columns={columns}
          propsFilter={{
            user_id: searchParams.get('userId'),
            status: searchParams.get('status')
          }}
          searchChildren={
            activeFilters.length > 0 && (
              <Box display="flex" flexWrap="wrap" alignItems="center" gap={0.5}>
                {activeFilters.map((label) => (
                  <Chip key={label} size="small" label={label} />
                ))}
                <Chip
                  size="small"
                  variant="outlined"
                  label="Clear filters"
                  onClick={clearFilters}
                />
              </Box>
            )
          }
          moreActions={[
            {
              onClick: ({ row }) => askVerify(row, verifyRef),
              hidden: ({ row }) => row.verify && !!row.verified_by,
              icon: 'verified',
              color: 'primary',
              name: 'Mark verified'
            },
            {
              onClick: handleEdit,
              icon: 'edit',
              color: 'primary',
              name: 'Edit'
            },
            {
              onClick: ({ row }) => askVerify(row, unverifyRef),
              hidden: ({ row }) => !isConfirmed(row),
              icon: 'remove_done',
              color: 'red',
              name: 'Remove verification'
            },
            {
              onClick: ({ row }) => reverseRef.current.open(row.id),
              hidden: ({ row }) => row.status !== 'PAID',
              icon: 'undo',
              color: 'red',
              name: 'Reverse payment'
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
