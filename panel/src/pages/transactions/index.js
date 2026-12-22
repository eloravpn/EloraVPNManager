import { memo, useRef, useState } from 'react';
import CustomGrid from 'components/grid_data';
import { Box } from '@mui/system';
import { Stack, Typography } from '@mui/material';
import columns from './columns';
import { CancelOrder, ReversePayment, canCancelOrder } from '../components/correction';
import AddEdit from './add_edit';
import CustomDrawer from 'components/drawer';
import { Form, Formik } from 'formik';
import api from 'components/httpService/api';
import { Add } from '@mui/icons-material';
import Button from 'components/button';
import DatePicker from 'components/formik/date_picker';
import TextField from 'components/formik/textfield';
import UserSelect from 'pages/components/select/users';
import { periodParams } from 'pages/reports/periodUtils';
import { useSearchParams } from 'react-router-dom';
import Grid from 'components/grid';
import GLOBAL from 'components/variables';
import Info from './info';

const pageName = 'Transactions';

const EMPTY_FILTERS = {
  user_id: null,
  order_id: '',
  payment_id: '',
  start_date: null,
  end_date: null
};

// null drops the param
const toParams = (values) => ({
  user_id: values.user_id || null,
  order_id: values.order_id || null,
  payment_id: values.payment_id || null,
  ...periodParams(values)
});

const Transactions = () => {
  const createRef = useRef();
  const gridRef = useRef();
  const filterRef = useRef();
  const cancelRef = useRef();
  const reverseRef = useRef();
  const infoRef = useRef();

  let [searchParams] = useSearchParams();
  // the customer of the link stays in the filter when a date is added to it
  const initialFilters = { ...EMPTY_FILTERS, user_id: Number(searchParams.get('userId')) || null };

  const [item, setItem] = useState([]);

  const handleAlert = ({ row }, nameRef) => {
    setItem(row);
    nameRef.current.open();
  };

  const createRow = (data) => {
    gridRef.current.createRow(data);
    setItem({});
  };

  // the opposite of a manual row, ready to check and send
  const handleAdjust = ({ row }) => {
    setItem({ user_id: row.user_id, amount: -row.amount });
    createRef.current.changeStatus();
  };

  // canceling and reversing add rows to this list
  const refresh = () => gridRef.current.refresh();

  return (
    <>
      <Formik
        initialValues={initialFilters}
        onSubmit={(values) => {
          gridRef.current.mergeFilters(toParams(values));
          filterRef.current.onChange();
        }}
        onReset={() => gridRef.current.mergeFilters(toParams(initialFilters))}
      >
        <CustomDrawer ref={filterRef}>
          <Form>
            <Stack spacing={1} paddingLeft={1} mb={2}>
              <UserSelect name="user_id" label={'Users'} />
              <TextField name="order_id" label="Order ID" type="number" />
              <TextField name="payment_id" label="Payment ID" type="number" />
              <DatePicker name="start_date" label="From" />
              <DatePicker name="end_date" label="To (included)" />
            </Stack>
            <Grid container spacing={1}>
              <Grid item xs={9}>
                <Button fullWidth type={'submit'}>
                  Search
                </Button>
              </Grid>
              <Grid item xs={3}>
                <Button color="error" type={'reset'}>
                  reset
                </Button>
              </Grid>
            </Grid>
          </Form>
        </CustomDrawer>
      </Formik>
      <CancelOrder ref={cancelRef} onDone={refresh} />
      <ReversePayment ref={reverseRef} onDone={refresh} />

      <AddEdit pageName={pageName} refrence={createRef} initial={item} createRow={createRow} />
      <Info pageName={pageName} refrence={infoRef} initial={item} />
      <>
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
        </Box>

        <CustomGrid
          name="transactions"
          url={api.transactions}
          tabsName="type_"
          tabs={[{ name: 'All', id: null }, ...GLOBAL.type]}
          refrence={gridRef}
          columns={columns}
          propsFilter={{
            user_id: searchParams.get('userId')
          }}
          moreActions={[
            {
              onClick: (data) => handleAlert(data, infoRef),
              icon: 'info',
              color: 'seconadry',
              name: 'Info'
            },
            {
              onClick: ({ row }) => cancelRef.current.open(row.order_id),
              hidden: ({ row }) => !canCancelOrder(row.order),
              icon: 'cancel',
              color: 'red',
              name: 'Cancel order'
            },
            {
              onClick: ({ row }) => reverseRef.current.open(row.payment_id),
              hidden: ({ row }) => !row.payment_id,
              icon: 'undo',
              color: 'red',
              name: 'Reverse payment'
            },
            {
              onClick: handleAdjust,
              hidden: ({ row }) =>
                !!(row.order_id || row.payment_id || row.reverses_transaction_id || !row.user_id),
              icon: 'edit_note',
              color: 'red',
              name: 'Adjust'
            }
          ]}
          paginateServ={true}
          showFilter={() => filterRef.current.onChange()}
          defaultSort={{ value: 'modified', ASC: false }}
          sortItem={[
            { id: 'created', name: 'Created' },
            { id: 'modified', name: 'Modified' }
          ]}
        />
      </>
    </>
  );
};

export default memo(Transactions);
