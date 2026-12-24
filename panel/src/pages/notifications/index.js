import { Add, Send } from '@mui/icons-material';
import { Stack } from '@mui/material';
import { Box } from '@mui/system';
import Button from 'components/button';
import FilterDrawer from 'components/filter_drawer';
import PageHeader from 'components/page_header';
import CustomGrid from 'components/grid_data';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import GLOBAL from 'components/variables';
import { memo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { convertByteToInt } from 'utils';
import { Danger } from '../components/alert';
import AddEdit from './add_edit';
import columns from './columns';
import Information from './info';
import Select from 'components/formik/select';
import SelectBadge from 'components/formik/badge';
import Chip from 'components/chip';

const pageName = 'Notifications';
const EMPTY_FILTERS = { type_: null, approve: -1 };
const url = api.notifications;

const Notifications = () => {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  // Set by the campaigns list when a failed count is clicked.
  const campaignId = searchParams.get('campaign_id');

  const createRef = useRef();
  const gridRef = useRef();
  const filterRef = useRef();
  const deleteRef = useRef();
  const infoRef = useRef();

  const [data] = useState([]);
  const [item, setItem] = useState([]);
  const [isLoadingDelete, setIsLoadingDelete] = useState(false);

  const handleAlert = ({ row }, nameRef) => {
    setItem(row);
    nameRef.current.open();
  };

  const HandleInfo = ({ row }) => {
    infoRef.current.changeStatus();
    setItem({ ...row, data_limit: convertByteToInt(row.data_limit) });
  };
  const handleEdit = ({ row }) => {
    createRef.current.changeStatus();
    setItem({
      ...row,
      data_limit: convertByteToInt(row.data_limit)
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
      .delete(`${url}/${item?.id}`)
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
      <FilterDrawer ref={filterRef} gridRef={gridRef} initialValues={EMPTY_FILTERS}>
        <Select options={GLOBAL.typeNotifications} name="type_" label="Type" />
        <SelectBadge
          options={[
            { id: -1, name: 'All' },
            { id: 0, name: 'Not approved' },
            { id: 1, name: 'Approved' }
          ]}
          name="approve"
          label="Approval"
        />
      </FilterDrawer>
      <Danger
        refrence={deleteRef}
        onDelete={handleDelete}
        onDeleteLoading={isLoadingDelete}
        title={`Delete notification #${item?.id}? This can't be undone.`}
      />

      <Information pageName={pageName} refrence={infoRef} initial={item} />

      <AddEdit
        pageName={pageName}
        refrence={createRef}
        initial={item}
        createRow={createRow}
        editRow={editRow}
      />
      <Box>
        <PageHeader title={pageName}>
          <Button variant="outlined" onClick={() => navigate('/campaigns/new')} icon={<Send />}>
            Send campaign
          </Button>
          <Button
            onClick={() => {
              createRef.current.changeStatus();
              setItem('');
            }}
            icon={<Add />}
          >
            New notification
          </Button>
        </PageHeader>
        {campaignId && (
          <Chip
            label={`Campaign #${campaignId}`}
            onDelete={() => {
              searchParams.delete('campaign_id');
              setSearchParams(searchParams);
            }}
          />
        )}
        <CustomGrid
          key={campaignId ?? 'all'}
          propsFilter={campaignId ? { campaign_id: campaignId } : {}}
          name="notifications"
          tabsName="status"
          tabs={[{ name: 'All', id: null }, ...GLOBAL.statusNotifications]}
          url={url}
          refrence={gridRef}
          data={data}
          columns={columns}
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
              onClick: HandleInfo,
              icon: 'info',
              color: 'primary',
              name: 'Info'
            }
          ]}
          paginateServ={true}
          showFilter={() => filterRef.current.onChange()}
          sortItem={[
            { id: 'created', name: 'Created' },
            { id: 'modified', name: 'Modified' },
            { id: 'type', name: 'Type' },
            { id: 'engine', name: 'Level' },
            { id: 'status', name: 'Status' },
            { id: 'approve', name: 'Approve' }
          ]}
          defaultSort={{ value: 'created', ASC: false }}
        />
      </Box>
    </>
  );
};

export default memo(Notifications);
