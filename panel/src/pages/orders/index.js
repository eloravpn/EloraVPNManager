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
import { useSearchParams } from 'react-router-dom';
import { convertByteToInt } from 'utils';
import { CancelOrder, canCancelOrder } from '../components/correction';
import AddEdit from './add_edit';
import columns from './columns';

const pageName = 'Orders';

const Orders = () => {
  const createRef = useRef();
  const gridRef = useRef();
  const filterRef = useRef();
  const cancelRef = useRef();

  const { orders } = useOrders();
  let [searchParams] = useSearchParams();

  const [item, setItem] = useState([]);

  const handleEdit = ({ row }) => {
    createRef.current.changeStatus();
    setItem({ ...row, data_limit: convertByteToInt(row.data_limit) });
  };

  const createRow = (data) => {
    gridRef.current.createRow(data);
    setItem({});
  };

  const editRow = (data) => {
    gridRef.current.editRow(data);
    setItem({});
  };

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
      <CancelOrder ref={cancelRef} onDone={editRow} />

      <AddEdit
        pageName={pageName}
        refrence={createRef}
        initial={item}
        createRow={createRow}
        editRow={editRow}
      />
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
              onClick: ({ row }) => cancelRef.current.open(row.id),
              hidden: ({ row }) => !canCancelOrder(row),
              icon: 'cancel',
              color: 'red',
              name: 'Cancel order'
            },
            {
              onClick: handleEdit,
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
