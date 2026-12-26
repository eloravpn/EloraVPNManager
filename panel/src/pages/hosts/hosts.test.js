import { createRef } from 'react';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import axios from 'axios';
import toast from 'react-hot-toast';
import HttpService from 'components/httpService';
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
  default: ({ moreActions }) =>
    moreActions.map(({ name, onClick }) => (
      <button key={name} onClick={() => onClick({ row: mockRow })}>
        {name}
      </button>
    ))
}));
const mockRow = { id: 1, name: 'Old', enable: true, has_password: true };

const click = (name) => userEvent.click(screen.getByRole('button', { name }));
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

test.each([
  ['New host', 'New host', ''],
  ['Edit', 'Edit host', 'Old'],
  ['Copy', 'Copy host', 'Old copy']
])('%s opens the form', async (action, title, name) => {
  const get = jest.fn().mockResolvedValue({ data: { inbounds: [], total: 0 } });
  HttpService.mockReturnValue({ get });
  render(<Hosts />);
  await click(action);

  const dialog = await screen.findByRole('dialog');
  expect(within(dialog).getByText(title)).toBeInTheDocument();
  expect(dialog.querySelector('input[name="name"]')).toHaveValue(name);
  if (name) expect(get).toHaveBeenCalledWith('inbounds', { params: { host_id: 1 } });
  expect(await within(dialog).findByText(/^Connect to see/)).toBeInTheDocument();
});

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
