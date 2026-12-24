import { useEffect, useRef, useState } from 'react';
import CustomGrid from 'components/grid_data';
import { Box } from '@mui/system';
import { Add } from '@mui/icons-material';
import columns from './columns';
import HttpService from 'components/httpService';
import AddEdit from './add_edit';
import FilterDrawer from 'components/filter_drawer';
import PageHeader from 'components/page_header';
import { Form, Formik } from 'formik';
import api from 'components/httpService/api';
import { Danger } from '../components/alert';
import Http from 'components/httpService/Http';
import Button from 'components/button';
import SelectBadge from 'components/formik/badge';
import useHosts from 'hooks/useHosts';
import Select from 'components/formik/select';
import GLOBAL from 'components/variables';
import FormObserver from 'components/formik/observer';

const pageName = 'Inbounds';
const EMPTY_FILTERS = { enable: -1 };

const Inbounds = () => {
  const createRef = useRef();
  const gridRef = useRef();
  const filterRef = useRef();
  const deleteRef = useRef();
  const deleteClientsRef = useRef();

  const { getHosts, hosts, isLoading } = useHosts();

  useEffect(() => {
    getHosts();
    return () => {};
  }, [getHosts]);

  const [item, setItem] = useState([]);
  const [isLoadingDelete, setIsLoadingDelete] = useState(false);

  const handleAlert = ({ row }) => {
    setItem(row);
    deleteRef.current.open();
  };

  const handleDeleteClientsAlert = ({ row }) => {
    setItem(row);
    deleteClientsRef.current.open();
  };

  const handleEdit = ({ row }) => {
    createRef.current.changeStatus();
    setItem(row);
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
      .delete(`${api.inbounds}/${item?.id}`)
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

  const handleDeleteClients = () => {
    setIsLoadingDelete(true);
    HttpService()
      .post(`${api.middleware}/inbounds/${item?.id}/delete-all-clients`)
      .then(() => {
        deleteClientsRef.current.close();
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
      <FilterDrawer ref={filterRef} gridRef={gridRef} initialValues={EMPTY_FILTERS}>
        <SelectBadge name="enable" options={GLOBAL.allEnableStatus} label="Status" />
      </FilterDrawer>
      <Danger
        refrence={deleteRef}
        onDelete={handleDelete}
        onDeleteLoading={isLoadingDelete}
        title={`Delete "${item?.remark ?? 'No Name'}"? This can't be undone.`}
      />
      <Danger
        refrence={deleteClientsRef}
        onDelete={handleDeleteClients}
        onDeleteLoading={isLoadingDelete}
        title={`Delete all clients of "${item?.remark ?? 'No Name'}" on the server? This can't be undone.`}
      />
      <AddEdit
        pageName={pageName}
        refrence={createRef}
        initial={item}
        createRow={createRow}
        editRow={editRow}
      />
      <Box>
        <PageHeader title={pageName}>
          <Button
            onClick={() => {
              createRef.current.changeStatus();
              setItem('');
            }}
            icon={<Add />}
          >
            New inbound
          </Button>
        </PageHeader>

        <CustomGrid
          propsFilter={{ host_id: 0 }}
          searchChildren={
            <Formik initialValues={{ host_id: '0' }}>
              {() => (
                <Form>
                  <FormObserver onChange={(values) => gridRef.current.mergeFilters(values)} />
                  <Box mx={1} width={1}>
                    <Select
                      fullWidth={true}
                      size="small"
                      name="host_id"
                      label="Host"
                      options={[{ id: '0', name: 'All' }, ...hosts]}
                      isLoading={isLoading}
                    />
                  </Box>
                </Form>
              )}
            </Formik>
          }
          name="inbounds"
          url={api.inbounds}
          refrence={gridRef}
          columns={columns}
          moreActions={[
            {
              onClick: handleAlert,
              icon: 'delete',
              color: 'red',
              name: 'Delete'
            },
            {
              onClick: handleDeleteClientsAlert,
              icon: 'delete',
              color: 'red',
              name: 'Delete Clients'
            },
            {
              onClick: handleEdit,
              icon: 'edit',
              color: 'primary',
              name: 'Edit'
            }
          ]}
          paginateServ={false}
          // refresh={}
          showFilter={() => filterRef.current.onChange()}
          sortItem={[
            { id: 'created', name: 'Created' },
            { id: 'modified', name: 'Modified' },
            { id: 'remark', name: 'Remark' },
            { id: 'address', name: 'Address' },
            { id: 'sni', name: 'SNI' },
            { id: 'request_host', name: 'Request Host' }
          ]}
          defaultSort={{ value: 'created', ASC: false, host_id: 0 }}
        />
      </Box>
    </>
  );
};

export default Inbounds;
