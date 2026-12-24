import { Routes, Route, Navigate, useLocation } from 'react-router-dom';
import Hosts from '../pages/hosts';
import Login from '../pages/login';
import Layout from '../layout';
import { Box, Button, Typography } from '@mui/material';
import { lazy, Suspense, useCallback } from 'react';
import Dashboard from '../pages/dashboard';
import Inbounds from '../pages/inbounds';
import InboundConfigs from 'pages/inbounds_configs';
import Accounts from 'pages/accounts';
import config from 'config';
import Users from '../pages/users';
import PropTypes from 'prop-types';
import Orders from 'pages/orders';
import OrderDetails from 'pages/orders/details';
import Services from '../pages/services';
import Payments from 'pages/payments';
import Transactions from 'pages/transactions';
import Settings from 'pages/settings';
import Zones from 'pages/zones';
import Notifications from 'pages/notifications';
import Campaigns from 'pages/campaigns';
import CampaignComposer from 'pages/campaigns/new';
import InviteCampaign from 'pages/campaigns/invite';
import Discounts from 'pages/discounts';
import AutoMessages from 'pages/auto_messages';
import DiscountForm from 'pages/discounts/form';
import DiscountResults from 'pages/discounts/results';
import MoneyReport from 'pages/reports';
import Statement from 'pages/reports/Statement';

// The help code did not download. React.lazy remembers that, so only a reload can recover.
const HelpLoadFailed = () => (
  <Box role="alert" p={2}>
    <Typography mb={2}>
      راهنما بارگذاری نشد
      <br />
      Help could not be loaded
    </Typography>
    <Button variant="contained" onClick={() => window.location.reload()}>
      تلاش دوباره / Retry
    </Button>
  </Box>
);

// on demand: the Markdown library is only needed here
const HelpPage = lazy(() => import('pages/help').catch(() => ({ default: HelpLoadFailed })));
const help = (audience) => (
  <Suspense fallback={null}>
    <HelpPage audience={audience} />
  </Suspense>
);

const Routerr = () => {
  const PrivateRoute = ({ children }) => {
    var user = localStorage.getItem(`${config.appPrefix}_appData`);
    user = JSON.parse(user);
    const location = useLocation();

    return user?.value?.token ? (
      <>{children}</>
    ) : (
      <Navigate to="/login" replace state={{ from: location }} />
    );
  };
  const CheckRoute = useCallback(({ children }) => {
    var user = localStorage.getItem(`${config.appPrefix}_appData`);
    user = JSON.parse(user);
    return user?.value?.token ? <Navigate to={config.pathToLogin} replace /> : <>{children}</>;
  }, []);
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <CheckRoute>
            <Login />
          </CheckRoute>
        }
      />
      {/* customers open this from the bot, without a login */}
      <Route path="/guide/*" element={help('customers')} />
      <Route element={<Layout />}>
        <Route
          path="/"
          element={
            <PrivateRoute>
              <Dashboard />
            </PrivateRoute>
          }
        />
        <Route
          path="dashboard"
          element={
            <PrivateRoute>
              <Dashboard />
            </PrivateRoute>
          }
        />
        <Route
          path="hosts"
          element={
            <PrivateRoute>
              <Hosts />
            </PrivateRoute>
          }
        />
        <Route
          path="inbounds"
          element={
            <PrivateRoute>
              <Inbounds />
            </PrivateRoute>
          }
        />
        <Route
          path="inbounds/configs"
          element={
            <PrivateRoute>
              <InboundConfigs />
            </PrivateRoute>
          }
        />
        <Route
          path="accounts"
          element={
            <PrivateRoute>
              <Accounts />
            </PrivateRoute>
          }
        />
        <Route
          path="users"
          element={
            <PrivateRoute>
              <Users />
            </PrivateRoute>
          }
        />
        <Route
          path="users/:id/statement"
          element={
            <PrivateRoute>
              <Statement />
            </PrivateRoute>
          }
        />
        <Route
          path="reports"
          element={
            <PrivateRoute>
              <MoneyReport />
            </PrivateRoute>
          }
        />
        <Route
          path="orders"
          element={
            <PrivateRoute>
              <Orders />
            </PrivateRoute>
          }
        />
        <Route
          path="orders/:id"
          element={
            <PrivateRoute>
              <OrderDetails />
            </PrivateRoute>
          }
        />
        <Route
          path="services"
          element={
            <PrivateRoute>
              <Services />
            </PrivateRoute>
          }
        />
        <Route
          path="payments"
          element={
            <PrivateRoute>
              <Payments />
            </PrivateRoute>
          }
        />
        <Route
          path="transactions"
          element={
            <PrivateRoute>
              <Transactions />
            </PrivateRoute>
          }
        />
        <Route
          path="zones"
          element={
            <PrivateRoute>
              <Zones />
            </PrivateRoute>
          }
        />
        <Route
          path="notifications"
          element={
            <PrivateRoute>
              <Notifications />
            </PrivateRoute>
          }
        />
        <Route
          path="campaigns"
          element={
            <PrivateRoute>
              <Campaigns />
            </PrivateRoute>
          }
        />
        <Route
          path="campaigns/new"
          element={
            <PrivateRoute>
              <CampaignComposer />
            </PrivateRoute>
          }
        />
        <Route
          path="campaigns/invite"
          element={
            <PrivateRoute>
              <InviteCampaign />
            </PrivateRoute>
          }
        />
        <Route
          path="auto-messages"
          element={
            <PrivateRoute>
              <AutoMessages />
            </PrivateRoute>
          }
        />
        <Route
          path="discounts"
          element={
            <PrivateRoute>
              <Discounts />
            </PrivateRoute>
          }
        />
        <Route
          path="discounts/new"
          element={
            <PrivateRoute>
              <DiscountForm />
            </PrivateRoute>
          }
        />
        <Route
          path="discounts/:id/edit"
          element={
            <PrivateRoute>
              <DiscountForm />
            </PrivateRoute>
          }
        />
        <Route
          path="discounts/:id/results"
          element={
            <PrivateRoute>
              <DiscountResults />
            </PrivateRoute>
          }
        />
        <Route
          path="settings"
          element={
            <PrivateRoute>
              <Settings />
            </PrivateRoute>
          }
        />
        <Route path="help/*" element={<PrivateRoute>{help('operators')}</PrivateRoute>} />
      </Route>
    </Routes>
  );
};
Routerr.propTypes = {
  children: PropTypes.node
};

export default Routerr;
