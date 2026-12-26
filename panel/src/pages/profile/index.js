import { useState } from 'react';
import { Box } from '@mui/material';
import PageHeader from 'components/page_header';
import Tabs from 'components/tabs';
import Preferences from './Preferences';
import Profile from './Profile';
import Security from './Security';
import Telegram from './Telegram';

const TABS = [
  { id: 'profile', name: 'Profile', Content: Profile },
  { id: 'security', name: 'Security', Content: Security },
  { id: 'telegram', name: 'Telegram', Content: Telegram },
  { id: 'preferences', name: 'Preferences', Content: Preferences }
];

const MyProfile = () => {
  const [tab, setTab] = useState('profile');
  const { Content } = TABS.find(({ id }) => id === tab);

  return (
    <>
      <PageHeader title="My profile" />
      <Tabs
        name="profile-tabs"
        label="Profile sections"
        panelId="profile-panel"
        value={tab}
        tabs={TABS}
        onChange={(event, value) => setTab(value)}
      />
      <Box
        role="tabpanel"
        id="profile-panel"
        aria-labelledby={`profile-panel-${tab}`}
        sx={{ mt: 3, maxWidth: 560 }}
      >
        <Content />
      </Box>
    </>
  );
};

export default MyProfile;
