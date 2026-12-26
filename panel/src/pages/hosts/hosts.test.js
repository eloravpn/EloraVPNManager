import { createRef } from 'react';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import axios from 'axios';
import toast from 'react-hot-toast';
import HttpService from 'components/httpService';
import AddEdit from './add_edit/AddEdit';
import HostCheckDialog from './check';
import Hosts from '.';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('axios', () => ({ __esModule: true, default: { create: jest.fn() } }));
// the real one reads settings that the page loads
jest.mock('../../config', () => ({ __esModule: true, default: { appPrefix: 'test' } }));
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

// the grid only has to offer the row actions
jest.mock('components/grid_data', () => ({
  __esModule: true,
  default: ({ moreActions }) => (
    <button onClick={() => moreActions.find((a) => a.name === 'Test').onClick({ row: mockRow })}>
      Test
    </button>
  )
}));
const mockRow = { id: 1, name: 'Old' };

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
  return { post, put, field, refrence };
};

const click = (name) => userEvent.click(screen.getByRole('button', { name }));
const save = () => click('Save');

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

test.each(['192.0.2.10', 'panel.example.com'])(
  'a host whose ip the server leaves out can be saved (%s)',
  async (domain) => {
    const { put, field } = openForm({ ...row, ip: null, domain });
    expect(field('ip')).toHaveValue('');
    await save();

    await waitFor(() => expect(put).toHaveBeenCalled());
    expect(put.mock.calls[0][1].ip).toBe('');
  }
);

test('an ip that is not IPv4 is refused', async () => {
  const { put, field } = openForm(row);
  await userEvent.clear(field('ip'));
  await userEvent.type(field('ip'), 'panel.example.com');
  await save();

  expect(await screen.findByText('Is not in correct IP Address')).toBeInTheDocument();
  expect(put).not.toHaveBeenCalled();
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

test('a host without a saved password says so and can still be renamed', async () => {
  const { put, field } = openForm({ ...row, has_password: false });
  expect(screen.getByText('No password saved')).toBeInTheDocument();
  await userEvent.clear(field('name'));
  await userEvent.type(field('name'), 'New');
  await save();

  await waitFor(() => expect(put).toHaveBeenCalled());
});

test.each(['0', '65536', '20.5', 'abc'])('port %s is refused', async (port) => {
  const { put, field } = openForm(row);
  await userEvent.clear(field('port'));
  await userEvent.type(field('port'), port);
  await save();

  expect(
    await screen.findByText('Port must be a whole number between 1 and 65535')
  ).toBeInTheDocument();
  expect(put).not.toHaveBeenCalled();
});

const answer = (message) => ({
  data: {
    ok: false,
    steps: [
      { key: 'address', status: 'ok', message: 'panel.example.com was found' },
      { key: 'port', status: 'fail', message },
      { key: 'https', status: 'warn', message: 'Certificate expires in 3 days' },
      { key: 'sign_in', status: 'ok', message: 'Signed in' },
      { key: 'version', status: 'ok', message: 'x-ui 3.5.0' },
      { key: 'xray', status: 'ok', message: 'Xray is running' },
      { key: 'inbounds', status: 'ok', message: '2 inbounds found' },
      { key: 'customer_addresses', status: 'skipped', message: 'Not checked' }
    ],
    inbounds: []
  }
});
const REFUSED = 'panel.example.com refused port 2053.';

const openList = (post) => {
  HttpService.mockReturnValue({ post });
  render(<Hosts />);
  return click('Test');
};

test('Test on a saved host lists every step', async () => {
  const post = jest.fn().mockResolvedValue(answer(REFUSED));
  await openList(post);

  const result = await screen.findByRole('status');
  expect(await within(result).findByText(REFUSED)).toBeInTheDocument();
  expect(post.mock.calls[0][0]).toBe('middleware/hosts/1/test-connection');
  expect(
    within(result)
      .getAllByRole('listitem')
      .map((item) => item.textContent)
  ).toEqual([
    'Address: OKpanel.example.com was found',
    `Port: Failed${REFUSED}`,
    'HTTPS certificate: WarningCertificate expires in 3 days',
    'Sign-in: OKSigned in',
    'x-ui version: OKx-ui 3.5.0',
    'Xray: OKXray is running',
    'Inbounds: OK2 inbounds found',
    'Customer addresses: SkippedNot checked'
  ]);
});

test('Test connection in the form sends the unsaved values and saves nothing', async () => {
  const { post, put, field } = openForm(row);
  post.mockResolvedValue(answer(REFUSED));
  // the name is not needed to check a connection
  await userEvent.clear(field('name'));
  await userEvent.clear(field('port'));
  await userEvent.type(field('port'), '2096');
  await click('Test connection');

  expect(await screen.findByText(REFUSED)).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(1);
  expect(post.mock.calls[0].slice(0, 2)).toEqual([
    'middleware/hosts/test-connection',
    { ...saved, name: '', port: '2096', id: 1, password: '' }
  ]);
  expect(put).not.toHaveBeenCalled();
});

test('the form stays open while and after a check', async () => {
  const { post, put, field, refrence } = openForm(row);
  let finish;
  post.mockReturnValue(new Promise((resolve) => (finish = resolve)));
  await userEvent.clear(field('name'));
  await userEvent.type(field('name'), 'Typed');
  await click('Test connection');

  expect(await screen.findByRole('progressbar', { name: 'Checking' })).toBeInTheDocument();
  expect(field('name')).toHaveValue('Typed');
  await act(async () => finish(answer(REFUSED)));
  expect(await screen.findByText(REFUSED)).toBeInTheDocument();
  await click('close');
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());

  expect(field('name')).toHaveValue('Typed');
  expect(refrence.current.changeStatus).not.toHaveBeenCalled();
  expect(put).not.toHaveBeenCalled();
});

test('Test connection marks the missing fields and does not send', async () => {
  const { post, field } = openForm('');
  await userEvent.type(field('domain'), 'new.example.com');
  await click('Test connection');

  expect(await screen.findByText('password is a required field')).toBeInTheDocument();
  expect(screen.queryByText('name is a required field')).not.toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();
});

test.each([
  [
    'Enter the password again: the address changed.',
    'Enter the password again: the address changed.'
  ],
  [[{ loc: ['body', 'port'], msg: 'bad' }], 'The check could not run. Try again.']
])('a refused request shows the reason from the server (%#)', async (detail, shown) => {
  await openList(jest.fn().mockRejectedValue({ response: { status: 400, data: { detail } } }));

  expect(await screen.findByText(shown)).toBeInTheDocument();
});

test.each([[{}], [{ steps: 'x' }], [null]])(
  'an answer without steps is a failed check (%#)',
  async (data) => {
    await openList(jest.fn().mockResolvedValue({ data }));

    expect(await screen.findByText('The check could not run. Try again.')).toBeInTheDocument();
  }
);

test('only a quiet request hides the network error message', async () => {
  const use = jest.fn();
  axios.create.mockReturnValue({ interceptors: { response: { use } } });
  jest.requireActual('components/httpService').default();
  const failed = use.mock.calls[0][1];
  const showError = jest.spyOn(toast, 'error').mockReturnValue('');

  const quiet = { code: 'ERR_NETWORK', config: { quiet: true } };
  await expect(failed(quiet)).rejects.toBe(quiet);
  expect(showError).not.toHaveBeenCalled();

  const normal = { code: 'ERR_NETWORK', config: {} };
  await expect(failed(normal)).rejects.toBe(normal);
  expect(showError).toHaveBeenCalledTimes(1);

  // and the check asks for it
  const post = jest.fn().mockResolvedValue(answer(REFUSED));
  await openList(post);
  expect(await screen.findByText(REFUSED)).toBeInTheDocument();
  expect(post.mock.calls[0][2]).toEqual({ quiet: true });
});

test('Test again repeats the request', async () => {
  const post = jest
    .fn()
    .mockResolvedValueOnce(answer(REFUSED))
    .mockResolvedValueOnce(answer('Port 2053 is open, 5 ms'));
  await openList(post);
  await screen.findByText(REFUSED);
  await click('Test again');

  expect(await screen.findByText('Port 2053 is open, 5 ms')).toBeInTheDocument();
  expect(post.mock.calls[1]).toEqual(post.mock.calls[0]);
});

test('closing while it runs ignores the late answer', async () => {
  let finish;
  const post = jest
    .fn()
    .mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
    .mockReturnValueOnce(new Promise(() => {}));
  HttpService.mockReturnValue({ post });
  const dialog = createRef();
  render(<HostCheckDialog ref={dialog} />);

  act(() => dialog.current.run('first', undefined, 'First'));
  await click('close');
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  act(() => dialog.current.run('second', undefined, 'Second'));
  await act(async () => finish(answer(REFUSED)));

  expect(screen.getByText('Checking Second...')).toBeInTheDocument();
  expect(screen.queryByText(REFUSED)).not.toBeInTheDocument();
});
