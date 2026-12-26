import { memo, useRef, useState, useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import Tabs from 'components/tabs';
import { Box } from '@mui/system';
import { Alert, Grid, Tooltip, Typography } from '@mui/material';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Button from 'components/button';
import { getAllSettings } from 'services/settingService';
import TelgramSettings from './add_edit/Telegram';
import InviteFriends from './add_edit/InviteFriends';
import ActivityLog from './add_edit/ActivityLog';
import { useCallback } from 'react';
import SSL from './add_edit/SSL';
import Basic from './add_edit/Basic';
import Commerce from './Commerce';

const pageName = 'Settings';

const tabs = [
  { id: 'basic', name: 'Basic' },
  { id: 'commerce', name: 'Commerce' },
  { id: 'telegram', name: 'Telegram Bot' },
  { id: 'invite', name: 'Invite Friends' },
  { id: 'activity', name: 'Activity Log' },
  { id: 'ssl', name: 'SSL' }
];

const Settings = () => {
  const createRef = useRef();

  const [data] = useState([]);
  const [item, setItem] = useState([]);
  const [isLoadingDelete, setIsLoadingDelete] = useState(false);

  const [settings, setSettings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [success, setSuccess] = useState(null);
  const [managedByDocker, setManagedByDocker] = useState(false);
  const location = useLocation();
  const [activeTab, setActiveTab] = useState(() =>
    tabs.some((t) => t.id === location.state?.tab) ? location.state.tab : 'basic'
  );

  // Once opened, the invite form stays mounted so switching tabs keeps unsaved edits.
  const [inviteOpened, setInviteOpened] = useState(activeTab === 'invite');

  const handleTabChange = (event, newValue) => {
    setActiveTab(newValue);
    if (newValue === 'invite') setInviteOpened(true);
  };

  // Fetch settings from the backend
  const fetchSettings = useCallback(async () => {
    try {
      setLoading(true);
      const data = await getAllSettings();
      const dataMapped = data.reduce((obj, item) => ({ ...obj, [item.key]: item.value }), {});
      setSettings(dataMapped);
    } catch (err) {
      setError('Failed to load settings');
    } finally {
      setLoading(false);
    }
  }, []);

  // Load settings on component mount
  useEffect(() => {
    fetchSettings();
    HttpService()
      .get(api.version)
      .then(({ data }) => setManagedByDocker(Boolean(data.managed_by_docker)))
      .catch((err) => console.error('Error fetching version:', err));
  }, []);

  // Tabs remount on every switch, so keep the loaded settings in step with what was saved.
  const handleSaved = useCallback((values) => setSettings((prev) => ({ ...prev, ...values })), []);

  const RestartButton = () => {
    const [countdown, setCountdown] = useState(0);
    const intervalRef = useRef(null);

    const handleRestart = async () => {
      if (countdown > 0) {
        window.alert('Please, wait to restart');
        return;
      }

      if (!window.confirm('Are you sure you want to restart the server?')) {
        return;
      }

      setCountdown(60);

      intervalRef.current = setInterval(() => {
        setCountdown((prev) => {
          if (prev <= 1) {
            clearInterval(intervalRef.current);
            return 0;
          }
          return prev - 1;
        });
      }, 1000);

      try {
        await HttpService().post(`${api.restart}`);
      } catch (error) {
        console.error('Restart failed:', error);
      }
    };

    useEffect(() => {
      return () => {
        if (intervalRef.current) {
          clearInterval(intervalRef.current);
        }
      };
    }, []);

    return (
      <Tooltip
        title={
          countdown > 0 ? 'Please wait for the restart to complete' : 'Click to restart server'
        }
        arrow
      >
        <span>
          {' '}
          {/* Wrapper needed for disabled button tooltip */}
          <Button onClick={handleRestart} variant="outlined" disabled={countdown > 0}>
            {countdown > 0 ? `Restarting (${countdown}s)` : 'Restart server'}
          </Button>
        </span>
      </Tooltip>
    );
  };

  return (
    <>
      <Box>
        <Grid container spacing={12} rowSpacing={2}>
          <Grid item xs={12} md={3}>
            <Typography variant="h4" component="h1" gutterBottom>
              {pageName}
            </Typography>
          </Grid>
        </Grid>

        <Box sx={{ width: '100%' }}>
          <Tabs
            name="form-tabs"
            label="Settings sections"
            panelId="settings-panel"
            value={activeTab}
            tabs={tabs}
            onChange={handleTabChange}
          />

          {/* These two apply as soon as they are saved, no restart. */}
          {!['invite', 'activity'].includes(activeTab) && (
            <Box sx={{ mt: 2 }}>
              <Alert severity="warning">
                Every change made here needs to be saved. Please restart the panel to apply changes.
              </Alert>
              <Box sx={{ m: 1 }}>
                <RestartButton />
              </Box>
            </Box>
          )}

          <Box
            role="tabpanel"
            id="settings-panel"
            aria-labelledby={`settings-panel-${activeTab}`}
            sx={{ mt: 1, p: 2 }}
          >
            {activeTab === 'telegram' && (
              <TelgramSettings
                initial={settings}
                onSaved={handleSaved}
                pageName={pageName}
                refrence={createRef}
              />
            )}
            {inviteOpened && (
              <div hidden={activeTab !== 'invite'}>
                <InviteFriends />
              </div>
            )}
            {activeTab === 'activity' && <ActivityLog />}
            {activeTab === 'ssl' && (
              <SSL
                initial={settings}
                onSaved={handleSaved}
                pageName={pageName}
                refrence={createRef}
                managedByDocker={managedByDocker}
              />
            )}
            {activeTab === 'basic' && (
              <Basic
                initial={settings}
                onSaved={handleSaved}
                pageName={pageName}
                refrence={createRef}
                managedByDocker={managedByDocker}
              />
            )}
            {activeTab === 'commerce' && (
              <Commerce initial={settings} pageName={pageName} refrence={createRef} />
            )}
          </Box>
        </Box>
      </Box>
    </>
  );
};

export default memo(Settings);
