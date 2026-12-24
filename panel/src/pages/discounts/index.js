import { Add } from '@mui/icons-material';
import { Box } from '@mui/system';
import { memo, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Button from 'components/button';
import PageHeader from 'components/page_header';
import CustomGrid from 'components/grid_data';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import Notification from 'components/toast';
import { getInviteBotName } from 'services/referralService';
import { Danger } from '../components/alert';
import { discountColumns } from './columns';
import { codeLink } from './discountFormat';
import { errorDetail } from '../campaigns/campaignFormat';

const url = api.discounts;

const Discounts = () => {
  const navigate = useNavigate();
  const gridRef = useRef();
  const deleteRef = useRef();
  const [target, setTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [botName, setBotName] = useState(null);

  useEffect(() => {
    getInviteBotName()
      .then(setBotName)
      .catch(() => setBotName(null));
  }, []);

  const copyLink = ({ row }) => {
    if (!botName) {
      Notification.danger('The bot name is not known yet, so the link cannot be built');
      return;
    }
    navigator.clipboard
      .writeText(codeLink(botName, row.code))
      .then(() => Notification.success('Link copied'))
      .catch(() => Notification.danger('Could not copy the link'));
  };

  const togglePause = ({ row }) => {
    HttpService()
      .post(`${url}/${row.id}/${row.active ? 'pause' : 'resume'}`)
      .then(() => {
        Http.success();
        gridRef.current.refresh();
      })
      .catch((err) => Http.error(err));
  };

  const askDelete = ({ row }) => {
    setTarget(row);
    deleteRef.current.open();
  };

  const handleDelete = () => {
    setDeleting(true);
    HttpService()
      .delete(`${url}/${target.id}`)
      .then(() => {
        Http.success();
        gridRef.current.refresh();
        deleteRef.current.close();
      })
      .catch((err) => {
        // Offers with uses are refused; the server says why.
        Notification.danger(errorDetail(err) || 'Could not delete the offer');
        deleteRef.current.close();
      })
      .finally(() => setDeleting(false));
  };

  const moreActions = [
    {
      onClick: ({ row }) => navigate(`/discounts/${row.id}/results`),
      icon: 'bar_chart',
      color: 'primary',
      name: 'Results'
    },
    {
      onClick: ({ row }) => navigate(`/discounts/${row.id}/edit`),
      icon: 'edit',
      color: 'primary',
      name: 'Edit'
    },
    {
      onClick: copyLink,
      icon: 'link',
      color: 'primary',
      name: 'Copy code link'
    },
    {
      onClick: togglePause,
      hidden: ({ row }) => !row.active,
      icon: 'pause_circle',
      color: 'primary',
      name: 'Pause'
    },
    {
      onClick: togglePause,
      hidden: ({ row }) => row.active,
      icon: 'play_circle',
      color: 'primary',
      name: 'Resume'
    },
    {
      onClick: ({ row }) => navigate('/discounts/new', { state: { from: row } }),
      icon: 'content_copy',
      color: 'primary',
      name: 'Duplicate'
    },
    { onClick: askDelete, icon: 'delete', color: 'red', name: 'Delete' }
  ];

  return (
    <>
      <Danger
        refrence={deleteRef}
        onDelete={handleDelete}
        onDeleteLoading={deleting}
        title={`Delete "${target?.name ?? ''}"? An offer that was already used cannot be deleted; pause it instead.`}
      />
      <Box>
        <PageHeader title="Discount Codes">
          <Button onClick={() => navigate('/discounts/new')} icon={<Add />}>
            New discount
          </Button>
        </PageHeader>
        <CustomGrid
          name="discounts"
          url={url}
          refrence={gridRef}
          columns={discountColumns}
          moreActions={moreActions}
          paginateServ={true}
          propsFilter={{}}
          sortItem={[]}
          defaultSort={{ value: 'created', ASC: false }}
        />
      </Box>
    </>
  );
};

export default memo(Discounts);
