import { Add } from '@mui/icons-material';
import { Stack, Typography } from '@mui/material';
import { Box } from '@mui/system';
import Button from 'components/button';
import CustomDrawer from 'components/drawer';
import Grid from 'components/grid';
import CustomGrid from 'components/grid_data';
import api from 'components/httpService/api';
import GLOBAL from 'components/variables';
import { Form, Formik } from 'formik';
import useOrders from 'hooks/useOrders';
import UserSelect from 'pages/components/select/users';
import { memo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { CancelOrder, canCancelOrder } from '../components/correction';
import { CompleteOrder, RefundOrder, TakePayment } from './actions';
import AddEdit from './add_edit';
import columns from './columns';
import { canCompleteOrder, canEditOrder, canPayOrder, canRefundOrder } from './rules';

const pageName = 'Orders';

const Orders = () => {
  const createRef = useRef();
  const gridRef = useRef();
  const filterRef = useRef();
  const cancelRef = useRef();
  const payRef = useRef();
  const completeRef = useRef();
  const refundRef = useRef();

  const { orders } = useOrders();
  let [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const [item, setItem] = useState([]);

  const handleEdit = ({ row }) => {
    createRef.current.changeStatus();
    setItem(row);
  };

  // the answers do not have the paid amount, and the balance changes too
  const refresh = () => gridRef.current.refresh();

  return (
    <>
      <Formik
        initialValues={{
          user_id: null,
          enable: null
        }}
        onSubmit={(values) => {
          gridRef.current.filters(values);
          filterRef.current.onChange();
        }}
      >
        <CustomDrawer ref={filterRef}>
          <Form>
            <Stack spacing={1} paddingLeft={1} mb={2}>
              <UserSelect name="user_id" label={'Users'} />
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
      <TakePayment ref={payRef} onDone={refresh} />
      <CompleteOrder ref={completeRef} onDone={refresh} />
      <RefundOrder ref={refundRef} onDone={refresh} />

      <AddEdit refrence={createRef} initial={item} onDone={refresh} />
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
            New order
          </Button>
        </Box>

        <CustomGrid
          tabsName="status"
          tabs={[{ name: 'All', id: null }, ...GLOBAL.statusOrder]}
          name="orders"
          url={api.orders}
          refrence={gridRef}
          data={orders}
          columns={columns}
          propsFilter={{
            user_id: searchParams.get('userId')
          }}
          moreActions={[
            {
              onClick: ({ row }) => navigate(`/orders/${row.id}`),
              icon: 'info',
              color: 'primary',
              name: 'Details'
            },
            {
              onClick: ({ row }) => payRef.current.open(row),
              hidden: ({ row }) => !canPayOrder(row),
              icon: 'payments',
              color: 'success',
              name: 'Take payment'
            },
            {
              onClick: ({ row }) => completeRef.current.open(row),
              hidden: ({ row }) => !canCompleteOrder(row),
              icon: 'task_alt',
              color: 'success',
              name: 'Complete by hand'
            },
            {
              onClick: ({ row }) => refundRef.current.open(row),
              hidden: ({ row }) => !canRefundOrder(row),
              icon: 'undo',
              color: 'red',
              name: 'Refund'
            },
            {
              onClick: ({ row }) => cancelRef.current.open(row.id),
              hidden: ({ row }) => !canCancelOrder(row),
              icon: 'cancel',
              color: 'red',
              name: 'Cancel order'
            },
            {
              onClick: handleEdit,
              hidden: ({ row }) => !canEditOrder(row),
              icon: 'edit',
              color: 'primary',
              name: 'Edit'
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

export default memo(Orders);
