import { memo, useRef, useState } from 'react';
import CustomGrid from 'components/grid_data';
import { Box } from '@mui/system';
import columns from './columns';
import HttpService from 'components/httpService';
import AddEdit from './add_edit';
import FilterDrawer from 'components/filter_drawer';
import PageHeader from 'components/page_header';
import api from 'components/httpService/api';
import { Danger } from '../components/alert';
import Http from 'components/httpService/Http';
import { convertByteToInt, emailGenerator, getExpireTime, uuidGenerator } from 'utils';
import Button from 'components/button';
import { Add } from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';
import SelectBadge from 'components/formik/badge';
import GLOBAL from 'components/variables';
import AddEditAccount from 'pages/accounts/add_edit';

const pageName = 'Services';
const EMPTY_FILTERS = { enable: null };

const Services = () => {
  const navigate = useNavigate();

  const createRef = useRef();
  const gridRef = useRef();
  const filterRef = useRef();
  const deleteRef = useRef();
  const createAccountRef = useRef();

  const [data] = useState([]);
  const [item, setItem] = useState([]);
  const [isLoadingDelete, setIsLoadingDelete] = useState(false);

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
  };

  const editRow = (data) => {
    gridRef.current.editRow(data);
    setItem({});
  };

  const handleDelete = () => {
    setIsLoadingDelete(true);
    HttpService()
      .delete(`${api.services}/${item?.id}`)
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
        <SelectBadge name="enable" options={GLOBAL.enableStatus} label="Status" />
      </FilterDrawer>
      <Danger
        refrence={deleteRef}
        onDelete={handleDelete}
        onDeleteLoading={isLoadingDelete}
        title={`Delete "${item?.name ?? 'No Name'}"? This can't be undone.`}
      />

      <AddEdit
        pageName={pageName}
        refrence={createRef}
        initial={item}
        createRow={createRow}
        editRow={editRow}
      />
      <AddEditAccount pageName={pageName} refrence={createAccountRef} initial={item} />
      <Box>
        <PageHeader title={pageName}>
          <Button
            onClick={() => {
              createRef.current.changeStatus();
              setItem('');
            }}
            icon={<Add />}
          >
            New service
          </Button>
        </PageHeader>
        <CustomGrid
          name="services"
          url={api.services}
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
            }
          ]}
          paginateServ={true}
          showFilter={() => filterRef.current.onChange()}
          sortItem={[
            { id: 'created', name: 'Created' },
            { id: 'modified', name: 'Modified' },
            { id: 'price', name: 'Price' },
            { id: 'duration', name: 'Duration' },
            { id: 'data_limit', name: 'Data Limit' }
          ]}
          defaultSort={{ value: 'created', ASC: false }}
        />
      </Box>
    </>
  );
};

export default memo(Services);
