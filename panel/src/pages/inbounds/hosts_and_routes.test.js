import { act, render, screen } from '@testing-library/react';
import dayjs from 'dayjs';
import { MemoryRouter } from 'react-router-dom';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import groups from 'layout/MenuConfig';
import Hosts from 'pages/hosts';
import AppRoutes from 'routes';
import { host, inbound } from './testing/data';
import { action, serve } from './testing/page';

jest.mock('axios', () => ({}));
jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('components/httpService/Http', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() }
}));
jest.mock('components/toast', () => ({
  __esModule: true,
  default: { success: jest.fn(), danger: jest.fn() }
}));
jest.mock('layout', () => {
  const { Outlet } = require('react-router-dom');
  return { __esModule: true, default: () => <Outlet /> };
});

test('Refresh on a host shows the new contact, or why it failed', async () => {
  const { post } = serve([], [{ ...host, last_contact_at: null }]);
  render(<Hosts />);
  expect(await screen.findByText('Never')).toBeInTheDocument();

  post.mockResolvedValue({
    data: { ...host, last_contact_at: dayjs().toISOString().slice(0, -1) }
  });
  await action(1, 'Refresh');
  expect(await screen.findByText('Just now')).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith('middleware/hosts/1/refresh');
  expect(Notification.success).toHaveBeenCalledWith('Germany was refreshed');

  post.mockResolvedValue({ data: { ...host, last_error: 'x-ui did not answer.' } });
  await action(1, 'Refresh');
  expect(await screen.findByText('Not reached since 1405/10/3 13:30')).toBeInTheDocument();
  expect(screen.getByText('x-ui did not answer.')).toBeInTheDocument();
  expect(Notification.danger).toHaveBeenCalledWith('x-ui did not answer.');
  expect(Notification.success).toHaveBeenCalledTimes(1);
});

test('leaving the hosts before an answer is not an error', async () => {
  let finish;
  const { post } = serve([], [host]);
  const page = render(<Hosts />);
  await screen.findByText('Germany');
  post.mockImplementation(() => new Promise((resolve) => (finish = resolve)));
  await action(1, 'Refresh');
  page.unmount();
  await act(async () => finish({ data: host }));
  expect(Notification.success).toHaveBeenCalledWith('Germany was refreshed');
  expect(Http.error).not.toHaveBeenCalled();
  expect(Notification.danger).not.toHaveBeenCalled();
});

test('the old address of the configs opens the one Inbounds page', async () => {
  const servers = groups.find(({ title }) => title === 'Servers');
  expect(servers.items.map(({ title }) => title)).toEqual(['Zones', 'Hosts', 'Inbounds']);

  localStorage.setItem('elora_appData', JSON.stringify({ value: { token: 'test' } }));
  serve([inbound]);
  render(
    <MemoryRouter initialEntries={['/inbounds/configs']}>
      <AppRoutes />
    </MemoryRouter>
  );
  expect(await screen.findByText('Main')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'Inbounds' })).toBeInTheDocument();
});
