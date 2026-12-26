import { Routes, Route, Navigate, useLocation } from 'react-router-dom';
import Hosts from '../pages/hosts';
import Login from '../pages/login';
import Layout from '../layout';
import LazyHelp from 'pages/help/LazyHelp';
import Dashboard from '../pages/dashboard';
import Inbounds from '../pages/inbounds';
import Accounts from 'pages/accounts';
import Admins from 'pages/admins';
import AdminGate from 'layout/AdminGate';
import OwnerRoute from './OwnerRoute';
import StartPage from './StartPage';
import { readToken } from 'utils/session';
import Users from '../pages/users';
import MyProfile from 'pages/profile';
import Orders from 'pages/orders';
import OrderDetails from 'pages/orders/details';
import Services from '../pages/services';
import Payments from 'pages/payments';
import Transactions from 'pages/transactions';
import Activity from 'pages/activity';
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

const PrivateRoute = ({ children }) => {
  const location = useLocation();
  return readToken() ? (
    <>{children}</>
  ) : (
    <Navigate to="/login" replace state={{ from: location }} />
  );
};

const CheckRoute = ({ children }) =>
  readToken() ? <Navigate to="/start" replace /> : <>{children}</>;

const Routerr = () => {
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
      <Route path="/guide/*" element={<LazyHelp audience="customers" />} />
      <Route
        element={
          <PrivateRoute>
            <AdminGate>
              <Layout />
            </AdminGate>
          </PrivateRoute>
        }
      >
        <Route path="start" element={<StartPage />} />
        <Route path="profile" element={<MyProfile />} />
        <Route path="/" element={<Dashboard />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="accounts" element={<Accounts />} />
        <Route path="users" element={<Users />} />
        <Route path="users/:id/statement" element={<Statement />} />
        <Route path="reports" element={<MoneyReport />} />
        <Route path="orders" element={<Orders />} />
        <Route path="orders/:id" element={<OrderDetails />} />
        <Route path="services" element={<Services />} />
        <Route path="payments" element={<Payments />} />
        <Route path="transactions" element={<Transactions />} />
        <Route path="notifications" element={<Notifications />} />
        <Route path="campaigns" element={<Campaigns />} />
        <Route path="campaigns/new" element={<CampaignComposer />} />
        <Route path="campaigns/invite" element={<InviteCampaign />} />
        <Route path="auto-messages" element={<AutoMessages />} />
        <Route path="discounts" element={<Discounts />} />
        <Route path="discounts/new" element={<DiscountForm />} />
        <Route path="discounts/:id/edit" element={<DiscountForm />} />
        <Route path="discounts/:id/results" element={<DiscountResults />} />
        <Route element={<OwnerRoute />}>
          <Route path="admins" element={<Admins />} />
          <Route path="hosts" element={<Hosts />} />
          <Route path="inbounds" element={<Inbounds />} />
          {/* the old page of the links */}
          <Route path="inbounds/configs" element={<Navigate to="/inbounds" replace />} />
          <Route path="zones" element={<Zones />} />
          <Route path="activity" element={<Activity />} />
          <Route path="settings" element={<Settings />} />
        </Route>
        <Route path="help/*" element={<LazyHelp audience="operators" />} />
      </Route>
    </Routes>
  );
};
export default Routerr;
