import { useEffect, useRef, useState } from 'react';
import toast from 'react-hot-toast';
import CustomGrid from 'components/grid_data';
import { Add } from '@mui/icons-material';
import { Box } from '@mui/material';
import columns from './columns';
import HttpService from 'components/httpService';
import AddEdit from './add_edit';
import HostCheckDialog from './check';
import SwitchLinks from 'pages/inbounds/links/Switch';
import FilterDrawer from 'components/filter_drawer';
import PageHeader from 'components/page_header';
import { Form, Formik } from 'formik';
import api from 'components/httpService/api';
import ConfirmRequest from 'pages/inbounds/ConfirmRequest';
import { hostAccounts, MAY_WORK } from 'pages/inbounds/state';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import Button from 'components/button';
import SelectBadge from 'components/formik/badge';
import GLOBAL from 'components/variables';
import useHostZones from 'hooks/useHostZones';
import Select from 'components/formik/select';
import FormObserver from 'components/formik/observer';

const pageName = 'Hosts';
const EMPTY_FILTERS = { enable: -1 };

const Hosts = () => {
  const createRef = useRef();
  const gridRef = useRef();
  const filterRef = useRef();
  const confirmRef = useRef();
  const checkRef = useRef();
  const switchRef = useRef();

  const [item, setItem] = useState([]);

  const { hostZones, isLoading: isLoadingZones, getHostZones } = useHostZones();
  useEffect(() => {
    getHostZones();

    return () => {};
  }, []);

  const handleDelete = ({ row }) =>
    confirmRef.current.open({
      texts: [
        `Delete "${row.name}"? Its inbounds and their links are deleted too. Elora's accounts on them are deleted on the server. This can't be undone.`
      ],
      label: 'Delete',
      method: 'delete',
      url: `${api.hosts}/${row.id}`
    });

  const handleTurnOff = ({ row }) =>
    confirmRef.current.open({
      texts: [
        `Turn off the accounts of "${row.name}" on the server? Connections with them stop working.`
      ],
      label: 'Turn off',
      method: 'post',
      url: `${api.middleware}/hosts/${row.id}/turn-off-accounts`
    });

  const handleStopTrying = ({ row }) =>
    confirmRef.current.open({
      texts: [
        `Stop trying to turn off accounts on "${row.name}"? Its accounts may still work on the server.`
      ],
      label: 'Stop trying',
      method: 'post',
      url: `${api.middleware}/hosts/${row.id}/stop-turning-off`
    });

  const handleEdit = ({ row }) => {
    createRef.current.changeStatus();
    setItem(row);
  };

  const createRow = (data) => {
    gridRef.current?.createRow(data);
    setItem({});
  };

  const editRow = (data) => {
    gridRef.current?.editRow(data);
    setItem({});
  };

  const handleTestConnection = ({ row }) => {
    checkRef.current.run(`${api.middleware}/hosts/${row.id}/test-connection`, undefined, row.name);
  };

  const handleRefresh = ({ row }) => {
    // an unreachable host takes seconds to fail
    const waiting = toast.loading(`Refreshing ${row.name}...`);
    HttpService()
      .post(`${api.middleware}/hosts/${row.id}/refresh`)
      .then(({ data }) => {
        // not this page's editRow: that would empty a form opened meanwhile
        // no grid any more when the admin left the page meanwhile
        gridRef.current?.editRow(data);
        if (data.last_error) Notification.danger(data.last_error);
        else Notification.success(`${row.name} was refreshed`);
      })
      .catch((err) => Http.error(err))
      .finally(() => toast.dismiss(waiting));
  };

  return (
    <>
      <FilterDrawer ref={filterRef} gridRef={gridRef} initialValues={EMPTY_FILTERS}>
        <SelectBadge name="enable" options={GLOBAL.allEnableStatus} label="Status" />
      </FilterDrawer>

      <HostCheckDialog ref={checkRef} />
      <SwitchLinks ref={switchRef} />

      <ConfirmRequest ref={confirmRef} onDone={() => gridRef.current?.refresh()} />
      <AddEdit
        pageName={pageName}
        refrence={createRef}
        initial={item}
        createRow={createRow}
        editRow={editRow}
      />
      <>
        <Box>
          <PageHeader title={pageName}>
            <Button
              onClick={() => {
                createRef.current.changeStatus();
                setItem('');
              }}
              icon={<Add />}
            >
              New host
            </Button>
          </PageHeader>
        </Box>
        <CustomGrid
          name="hosts"
          url={api.hosts}
          refrence={gridRef}
          columns={columns}
          searchChildren={
            <Formik initialValues={{ zone_id: '0' }}>
              {() => (
                <Form>
                  <FormObserver onChange={(values) => gridRef.current.mergeFilters(values)} />
                  <Select
                    size="small"
                    options={[{ id: '0', name: 'All' }, ...hostZones]}
                    isLoading={isLoadingZones}
                    name="zone_id"
                    label="Zone"
                  />
                </Form>
              )}
            </Formik>
          }
          moreActions={[
            {
              onClick: handleTestConnection,
              icon: 'info',
              color: 'green',
              name: 'Test'
            },
            {
              onClick: handleRefresh,
              icon: 'refresh',
              color: 'primary',
              name: 'Refresh'
            },
            {
              onClick: ({ row }) => switchRef.current.open({ host_id: row.id }),
              icon: 'sync',
              color: 'primary',
              name: 'Switch links to x-ui'
            },
            {
              onClick: handleTurnOff,
              icon: 'power_settings_new',
              color: 'primary',
              name: 'Turn off on the server',
              hidden: ({ row }) => hostAccounts(row).text !== MAY_WORK
            },
            {
              onClick: handleStopTrying,
              icon: 'cancel',
              color: 'primary',
              name: 'Stop trying',
              hidden: ({ row }) => row.accounts_off !== 'pending'
            },
            {
              onClick: handleDelete,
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
              // the form takes the settings and the inbounds of this host for a new one
              onClick: ({ row }) => handleEdit({ row: { ...row, id: undefined, copy_of: row.id } }),
              icon: 'content_copy',
              color: 'primary',
              name: 'Copy'
            }
          ]}
          paginateServ={false}
          showFilter={() => filterRef.current.onChange()}
          sortItem={[
            { id: 'created', name: 'Created' },
            { id: 'modified', name: 'Modified' },
            { id: 'domain', name: 'Panel address' },
            { id: 'name', name: 'Name' },
            { id: 'ip', name: 'IP' }
          ]}
          defaultSort={{ value: 'created', ASC: false }}
        />
      </>
    </>
  );
};

export default Hosts;
