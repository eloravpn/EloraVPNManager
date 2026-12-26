import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import CustomGrid from 'components/grid_data';
import { Box } from '@mui/system';
import { Add } from '@mui/icons-material';
import Button from 'components/button';
import columns from './columns';
import HttpService from 'components/httpService';
import AddEdit from './add_edit';
import Links from './links';
import FilterDrawer from 'components/filter_drawer';
import PageHeader from 'components/page_header';
import { Form, Formik } from 'formik';
import api from 'components/httpService/api';
import { Danger } from '../components/alert';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import SelectBadge from 'components/formik/badge';
import useHosts from 'hooks/useHosts';
import Select from 'components/formik/select';
import GLOBAL from 'components/variables';
import FormObserver from 'components/formik/observer';
import ConfirmRequest from './ConfirmRequest';
import { accountsState, MAY_WORK } from './state';

const pageName = 'Inbounds';
const EMPTY_FILTERS = { enable: -1 };

const lostLinks = ({ length } = []) => {
  if (!length) return '';
  return length === 1
    ? ' Its link is deleted too, and customers no longer get it.'
    : ` Its ${length} links are deleted too, and customers no longer get them.`;
};

const Inbounds = () => {
  const createRef = useRef();
  const gridRef = useRef();
  const filterRef = useRef();
  const confirmRef = useRef();
  const deleteClientsRef = useRef();
  const linksRef = useRef();
  const navigate = useNavigate();

  const { getHosts, hosts, isLoading } = useHosts();

  useEffect(() => {
    getHosts();
    return () => {};
  }, [getHosts]);

  const [item, setItem] = useState([]);
  const [isLoadingDelete, setIsLoadingDelete] = useState(false);

  const handleDelete = ({ row }) =>
    confirmRef.current.open({
      texts: [
        `Delete "${row.remark ?? 'No Name'}"?${lostLinks(row.links)} Elora's accounts on it are deleted on the server. This can't be undone.`
      ],
      label: 'Delete',
      method: 'delete',
      url: `${api.inbounds}/${row.id}`
    });

  const handleTurnOff = ({ row }) =>
    confirmRef.current.open({
      texts: [
        `Turn off the accounts of "${row.remark ?? 'No Name'}" on the server? Connections with them stop working.`
      ],
      label: 'Turn off',
      method: 'post',
      url: `${api.middleware}/inbounds/${row.id}/turn-off-accounts`
    });

  const handleDeleteClientsAlert = ({ row }) => {
    setItem(row);
    deleteClientsRef.current.open();
  };

  const handleEdit = ({ row }) => {
    createRef.current.changeStatus();
    setItem(row);
  };

  // no grid any more when the admin left the page meanwhile. The item stays: another form or
  // question may be open by now
  const editRow = (data) => gridRef.current?.editRow(data);

  const handleDeleteClients = () => {
    setIsLoadingDelete(true);
    HttpService()
      .post(`${api.middleware}/inbounds/${item?.id}/delete-all-clients`)
      .then(({ data }) => {
        // the server answers 200 also when x-ui refused
        if (data.result !== 'SUCCESS') {
          Notification.danger(data.message || 'The clients could not be deleted');
          return;
        }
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
      <ConfirmRequest ref={confirmRef} onDone={() => gridRef.current?.refresh()} />
      <Danger
        refrence={deleteClientsRef}
        onDelete={handleDeleteClients}
        onDeleteLoading={isLoadingDelete}
        title={`Delete all clients of "${item?.remark ?? 'No Name'}" on the server? This can't be undone.`}
      />
      <AddEdit pageName={pageName} refrence={createRef} initial={item} editRow={editRow} />
      <Links ref={linksRef} onChange={(row) => gridRef.current?.editRow(row)} />
      <Box>
        <PageHeader title={pageName}>
          <Button onClick={() => navigate('/hosts')} icon={<Add />}>
            Add inbounds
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
              onClick: ({ row }) => linksRef.current.open(row),
              icon: 'link',
              color: 'primary',
              name: 'Links'
            },
            {
              onClick: handleEdit,
              icon: 'edit',
              color: 'primary',
              name: 'Edit'
            },
            {
              onClick: handleDeleteClientsAlert,
              icon: 'delete_sweep',
              color: 'red',
              name: 'Delete clients'
            },
            {
              onClick: handleTurnOff,
              icon: 'power_settings_new',
              color: 'primary',
              name: 'Turn off on the server',
              hidden: ({ row }) => accountsState(row).text !== MAY_WORK
            },
            {
              onClick: handleDelete,
              icon: 'delete',
              color: 'red',
              name: 'Delete'
            }
          ]}
          // a phone loads 30 rows at a time, and more only with this
          paginateServ
          // refresh={}
          showFilter={() => filterRef.current.onChange()}
          sortItem={[
            { id: 'remark', name: 'Name' },
            { id: 'created', name: 'Created' },
            { id: 'modified', name: 'Modified' }
          ]}
          defaultSort={{ value: 'created', ASC: false }}
        />
      </Box>
    </>
  );
};

export default Inbounds;
