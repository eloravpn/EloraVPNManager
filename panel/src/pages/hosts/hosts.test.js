import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import AddEdit from './add_edit/AddEdit';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('components/httpService/Http', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() }
}));
jest.mock('hooks/useHostZones', () => {
  const zones = {
    getHostZones: jest.fn(),
    hostZones: [{ id: 2, name: 'Zone' }],
    isLoading: false
  };
  return { __esModule: true, default: () => zones };
});

const saved = {
  name: 'Old',
  domain: 'panel.example.com',
  port: 2053,
  username: 'admin',
  ip: '192.0.2.10',
  api_path: '/s/panel/api',
  enable: true,
  master: true,
  type: 'X-UI-MHSANAEI',
  host_zone_id: 2
};
const row = { id: 1, has_password: true, created_at: '2026-05-01T10:00:00', ...saved };
const HELPER = 'Leave empty to keep the saved password';

const openForm = (initial) => {
  const post = jest.fn().mockResolvedValue({ data: {} });
  const put = jest.fn().mockResolvedValue({ data: {} });
  HttpService.mockReturnValue({ post, put });
  const refrence = { current: { changeStatus: jest.fn() } };
  const { container } = render(
    <AddEdit refrence={refrence} initial={initial} createRow={jest.fn()} editRow={jest.fn()} />
  );
  const field = (name) => container.querySelector(`input[name="${name}"]`);
  return { post, put, field };
};

const save = () => act(() => userEvent.click(screen.getByRole('button', { name: 'Save' })));

test('editing keeps the saved password unless a new one is typed', async () => {
  const { put, field } = openForm(row);
  expect(field('password')).toHaveValue('');
  expect(screen.getByText(HELPER)).toBeInTheDocument();
  await userEvent.clear(field('name'));
  await userEvent.type(field('name'), 'New');
  await save();

  await waitFor(() => expect(put).toHaveBeenCalled());
  // only the form's own fields, not the whole row
  expect(put.mock.calls[0]).toEqual(['hosts/1', { ...saved, name: 'New', id: 1, password: '' }]);
});

test('a new host needs a password', async () => {
  const { post, field } = openForm('');
  expect(screen.queryByText(HELPER)).not.toBeInTheDocument();
  await userEvent.type(field('name'), 'New');
  await userEvent.type(field('domain'), 'new.example.com');
  await userEvent.type(field('port'), '2053');
  await userEvent.type(field('ip'), '192.0.2.11');
  await save();

  expect(await screen.findByText('password is a required field')).toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();
});
