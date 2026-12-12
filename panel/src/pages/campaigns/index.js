import { Add, PersonAdd } from '@mui/icons-material';
import { Stack, Typography } from '@mui/material';
import { Box } from '@mui/system';
import { memo, useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Button from 'components/button';
import CustomGrid from 'components/grid_data';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import api from 'components/httpService/api';
import Notification from 'components/toast';
import { separateNum } from 'utils';
import { Danger } from '../components/alert';
import { campaignColumns } from './columns';

const pageName = 'Campaigns';
const url = api.campaigns;
// Campaigns send about 60 messages a minute; refresh so the counts move.
const REFRESH_MS = 30000;

const Campaigns = () => {
  const navigate = useNavigate();
  const gridRef = useRef();
  const cancelRef = useRef();

  const [target, setTarget] = useState(null);
  const [isCanceling, setIsCanceling] = useState(false);
  const [hasSending, setHasSending] = useState(false);

  // The grid reports each loaded page; auto-refresh runs only while one is sending.
  const onRowsChange = useCallback((rows) => {
    setHasSending(rows.some((row) => row.status === 'sending'));
  }, []);

  useEffect(() => {
    if (!hasSending) return undefined;
    const timer = setInterval(() => gridRef.current?.refresh(), REFRESH_MS);
    return () => clearInterval(timer);
  }, [hasSending]);

  const handleCancelAsk = ({ row }) => {
    if (!row.counts?.pending) {
      Notification.danger('Nothing left to cancel');
      return;
    }
    setTarget(row);
    cancelRef.current.open();
  };

  const handleCancel = () => {
    setIsCanceling(true);
    HttpService()
      .post(`${url}/${target?.id}/cancel`)
      .then(() => {
        Http.success();
        gridRef.current.refresh();
        cancelRef.current.close();
      })
      .catch((err) => {
        Http.error(err);
      })
      .finally(() => {
        setIsCanceling(false);
      });
  };

  const pending = target?.counts?.pending ?? 0;
  const sent = target?.counts?.sent ?? 0;

  return (
    <>
      <Danger
        refrence={cancelRef}
        onDelete={handleCancel}
        onDeleteLabel={'Cancel campaign'}
        onDeleteLoading={isCanceling}
        title={`${separateNum(pending, ',', '')} pending messages will not be sent. ${separateNum(
          sent,
          ',',
          ''
        )} already delivered can't be recalled.`}
      />
      <Box>
        <Typography variant="h4" gutterBottom>
          {pageName}
        </Typography>
        <Stack direction="row" spacing={1} sx={{ mb: 1 }} flexWrap="wrap">
          <Button onClick={() => navigate('/campaigns/new')} icon={<Add />}>
            New campaign
          </Button>
          <Button onClick={() => navigate('/campaigns/invite')} icon={<PersonAdd />}>
            Invite friends
          </Button>
        </Stack>
        <CustomGrid
          name="campaigns"
          url={url}
          refrence={gridRef}
          columns={campaignColumns}
          moreActions={[
            {
              onClick: (data) => navigate('/campaigns/new', { state: { from: data.row } }),
              icon: 'content_copy',
              color: 'primary',
              name: 'Duplicate'
            },
            {
              onClick: handleCancelAsk,
              icon: 'block',
              color: 'red',
              name: 'Cancel campaign'
            }
          ]}
          paginateServ={true}
          propsFilter={{}}
          sortItem={[{ id: 'created', name: 'Created' }]}
          defaultSort={{ value: 'created', ASC: false }}
          onRowsChange={onRowsChange}
        />
      </Box>
    </>
  );
};

export default memo(Campaigns);
