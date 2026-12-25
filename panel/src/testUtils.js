import { render } from '@testing-library/react';
import { Provider } from 'react-redux';
import { applyMiddleware, createStore } from 'redux';
import ReduxThunk from 'redux-thunk';
import { MemoryRouter } from 'react-router-dom';
import reducers from 'store/reducers';

export const ADMIN = {
  id: 2,
  username: 'reza',
  role: 'admin',
  enable: true,
  must_change_password: false,
  full_name: 'Reza M.',
  email_address: null,
  phone_number: null,
  telegram_id: null,
  telegram_username: null,
  telegram_available: true,
  payment_bot_url: null,
  time_zone: 'Asia/Tehran',
  date_format: 'jalali',
  language: 'fa',
  start_page: 'dashboard',
  rows_per_page: 10,
  alert_receipts: true,
  alert_messages: true,
  alert_system: true
};
export const OWNER = { ...ADMIN, id: 1, username: 'sara', role: 'owner', full_name: 'Sara K.' };

export const signIn = (token = 'old') =>
  localStorage.setItem('elora_appData', JSON.stringify({ value: { token }, expiry: -1 }));
export const savedToken = () => JSON.parse(localStorage.getItem('elora_appData'))?.value?.token;

/** An answer of the API that is not a success, as axios rejects with it. */
export const refused = (status, detail) =>
  Object.assign(new Error(String(status)), { response: { status, data: { detail } } });

export const renderWithStore = (ui, { me = null, path = '/' } = {}) => {
  const store = createStore(reducers, { me }, applyMiddleware(ReduxThunk));
  const view = render(
    <Provider store={store}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </Provider>
  );
  return { store, ...view };
};
