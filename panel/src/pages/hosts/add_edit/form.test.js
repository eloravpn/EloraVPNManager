import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import { refused } from 'testUtils';
import AddEdit from './AddEdit';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('components/httpService/Http', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() }
}));
jest.mock('components/toast', () => ({ __esModule: true, default: { danger: jest.fn() } }));
// a row draws its chip each time it is drawn itself
let mockDrawn = [];
jest.mock('components/chip', () => ({
  __esModule: true,
  default: ({ label }) => {
    mockDrawn.push(label);
    return <span>{label}</span>;
  }
}));
jest.mock('hooks/useHostZones', () => {
  const zones = {
    getHostZones: () => {},
    hostZones: [
      { id: 2, name: 'Germany' },
      { id: 3, name: 'France' }
    ],
    isLoading: false
  };
  return { __esModule: true, default: () => zones };
});

const CHECK = 'middleware/hosts/test-connection';
const settings = {
  name: 'Old',
  domain: 'panel.example.com',
  port: 2053,
  username: 'admin',
  ip: '192.0.2.10',
  link_address: '',
  api_path: '/s/panel/api',
  enable: true,
  master: true,
  type: 'X-UI-MHSANAEI',
  host_zone_id: 2
};
const row = {
  ...settings,
  id: 1,
  link_address: null,
  has_password: true,
  inbounds_on: 2,
  host_zone: { id: 2, name: 'Germany' },
  created_at: '2026-05-01T10:00:00'
};
const VISION = 'xtls-rprx-vision';
const saved = (id, key, name, more) => ({
  id,
  key,
  remark: name,
  type: 'vless',
  protocol: 'vless',
  network: 'tcp',
  security: 'reality',
  port: 8000 + key,
  flow: null,
  x_ui_state: 'ok',
  links: [{ id: id + 100 }],
  ...more
});
const found = (key, remark, more) => ({
  key,
  remark,
  protocol: 'vless',
  port: 8000 + key,
  enable: true,
  network: 'tcp',
  security: 'reality',
  flow: VISION,
  can_flow: true,
  internal_only: false,
  available: true,
  ...more
});
const listed = (...inbounds) => ({
  data: {
    ok: true,
    steps: [{ key: 'inbounds', status: 'ok', message: `${inbounds.length} inbounds found` }],
    inbounds
  }
});
const FAST = saved(1001, 1, 'Fast', { flow: VISION });
const SLOW = saved(1002, 2, 'Slow');

/** `check`: the answers of x-ui, one for each Connect. */
const openForm = (initial, { inbounds = [], check = [], accounts = { 2: 1240, 3: 7 } } = {}) => {
  const answers = [...check];
  const server = {
    get: jest.fn((url) => {
      if (url === 'inbounds')
        return inbounds ? Promise.resolve({ data: { inbounds } }) : Promise.reject(new Error());
      return Promise.resolve({ data: { total: accounts[url.match(/\d+/)[0]] } });
    }),
    post: jest.fn((url) => Promise.resolve(url === CHECK ? answers.shift() : { data: {} })),
    put: jest.fn().mockResolvedValue({ data: {} })
  };
  HttpService.mockReturnValue(server);
  const refrence = { current: { close: jest.fn() } };
  const createRow = jest.fn();
  const editRow = jest.fn();
  const { container, unmount } = render(<AddEdit {...{ refrence, initial, createRow, editRow }} />);
  const field = (name) => container.querySelector(`input[name="${name}"]`);
  const fill = (name, value) => fireEvent.change(field(name), { target: { value } });
  const created = () => server.post.mock.calls.filter(([url]) => url === 'hosts');
  return { ...server, refrence, createRow, editRow, unmount, field, fill, created };
};

beforeEach(() => jest.clearAllMocks());

const button = (name) => screen.getByRole('button', { name });
const click = (name) => userEvent.click(button(name));
const tick = (name) => screen.getByRole('checkbox', { name });
const nameOf = (name) => screen.getByRole('textbox', { name: `Name of ${name}` });
const type = (input, value) => fireEvent.change(input, { target: { value } });
const connect = async () => {
  await waitFor(() => expect(button('Connect')).toBeEnabled());
  await click('Connect');
  await waitFor(() => expect(button('Connect')).toBeEnabled());
};
const confirm = async (name) =>
  userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name }));
const chooseZone = async (name) => {
  await userEvent.click(document.querySelector('#mui-component-select-host_zone_id'));
  await userEvent.click(await screen.findByRole('option', { name }));
};
const fillNew = async ({ fill }) => {
  fill('name', 'New');
  await chooseZone('Germany');
  fill('domain', 'new.example.com');
  fill('port', '2053');
  fill('username', 'admin');
  fill('password', 'typed');
};

test('a new host is saved with its ticked inbounds in one request', async () => {
  const form = openForm('', {
    check: [
      listed(
        found(1, 'Fast'),
        found(2, ' ', { flow: null, can_flow: false }),
        found(3, 'Third'),
        found(4, 'WG', { protocol: 'wireguard', available: false })
      )
    ]
  });
  await fillNew(form);
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
  await connect();

  expect(screen.getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual([
    '',
    'Type',
    'Network',
    'Security',
    'Port',
    'Name',
    'Flow'
  ]);
  expect(screen.getByText('0 of 3 selected')).toBeInTheDocument();
  expect(screen.getByText('Coming later')).toBeInTheDocument();
  expect(tick('WG (wireguard 8004)')).toBeDisabled();
  expect(screen.queryByRole('combobox', { name: 'Flow of VLESS 8002' })).not.toBeInTheDocument();
  await userEvent.click(tick('Fast (VLESS 8001)'));
  await userEvent.click(tick('VLESS 8002'));
  type(nameOf('Fast (VLESS 8001)'), 'Germany fast');
  expect(
    screen.getByText(
      '1,240 active accounts in zone Germany will be created on 2 inbounds within about a minute.'
    )
  ).toBeInTheDocument();
  await click('Save');

  await waitFor(() => expect(form.createRow).toHaveBeenCalled());
  expect(form.created()).toEqual([
    [
      'hosts',
      {
        ...settings,
        name: 'New',
        domain: 'new.example.com',
        port: '2053',
        password: 'typed',
        ip: '',
        api_path: '/panel/api',
        inbounds: [
          { key: 1, remark: 'Germany fast', flow: VISION },
          { key: 2, remark: 'VLESS 8002', flow: null }
        ]
      }
    ]
  ]);
  expect(form.refrence.current.close).toHaveBeenCalledTimes(1);
});

test('select all covers only what can be ticked', async () => {
  openForm(row, {
    inbounds: [FAST],
    check: [listed(found(1, 'x'), found(2, 'Two'), found(3, 'Later', { available: false }))]
  });
  await connect();
  expect(screen.getByText('1 of 2 selected')).toBeInTheDocument();
  await userEvent.click(tick('Select all'));

  expect(screen.getByText('2 of 2 selected')).toBeInTheDocument();
  expect(tick('Later (VLESS 8003)')).not.toBeChecked();
  await userEvent.click(tick('Select all'));
  expect(screen.getByText('0 of 2 selected')).toBeInTheDocument();
});

test('an edit without a change in the picker sends no inbounds and does not connect', async () => {
  const { put, post, get, field, fill } = openForm(row, { inbounds: [FAST, SLOW] });
  expect(field('password')).toHaveValue('');
  expect(screen.getByText('Leave empty to keep the saved password')).toBeInTheDocument();
  expect(await screen.findByText('2 of 2 selected')).toBeInTheDocument();
  expect(get).toHaveBeenCalledWith('inbounds', { params: { host_id: 1 } });
  // and back
  type(nameOf('Fast (VLESS 8001)'), 'Other');
  type(nameOf('Fast (VLESS 8001)'), 'Fast');
  await userEvent.click(tick('Slow (VLESS 8002)'));
  await userEvent.click(tick('Slow (VLESS 8002)'));
  fill('name', 'New');
  await click('Save');

  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls).toEqual([['hosts/1', { ...settings, id: 1, name: 'New', password: '' }]]);
  expect(put.mock.calls[0][1]).not.toHaveProperty('inbounds');
  expect(post).not.toHaveBeenCalled();
});

test('only the new and the changed inbounds are sent, always with the flow', async () => {
  const { put } = openForm(row, {
    inbounds: [FAST, SLOW, saved(1003, 3, 'Third')],
    check: [listed(found(1, 'a'), found(2, 'b'), found(3, 'c'), found(4, 'Four'))]
  });
  await connect();
  expect(nameOf('Fast (VLESS 8001)')).toHaveValue('Fast');
  type(nameOf('Fast (VLESS 8001)'), 'Faster');
  await userEvent.selectOptions(
    screen.getByRole('combobox', { name: 'Flow of Slow (VLESS 8002)' }),
    VISION
  );
  expect(screen.getByText(/connections on these inbounds may drop/)).toBeInTheDocument();
  await userEvent.click(tick('Four (VLESS 8004)'));
  await click('Save');

  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0][1].inbounds).toEqual([
    { key: 4, remark: 'Four', flow: VISION },
    { key: 1, remark: 'Faster', flow: VISION },
    { key: 2, remark: 'Slow', flow: VISION }
  ]);
  expect(put.mock.calls[0][1]).not.toHaveProperty('removed_inbounds');
});

test('a ticked inbound needs a name', async () => {
  const { put } = openForm(row, { inbounds: [FAST] });
  await screen.findByRole('table');
  type(nameOf('Fast (VLESS 8001)'), ' ');
  await click('Save');

  expect(await screen.findByText('Enter a name')).toBeInTheDocument();
  expect(put).not.toHaveBeenCalled();
});

test('unticking asks, and a server that cannot be reached leads to "Remove from Elora only"', async () => {
  const { put, editRow } = openForm(row, { inbounds: [FAST, SLOW] });
  await screen.findByRole('table');
  await userEvent.click(tick('Fast (VLESS 8001)'));
  await click('Save');

  const dialog = await screen.findByRole('dialog');
  expect(dialog).toHaveTextContent('Remove Fast (VLESS 8001) from this host?');
  expect(dialog).toHaveTextContent('1 link will be deleted');
  expect(dialog).toHaveTextContent('are deleted on the server');
  expect(put).not.toHaveBeenCalled();

  put.mockRejectedValueOnce(
    refused(409, { code: 'accounts_not_removed', message: 'No answer. Nothing was removed.' })
  );
  await confirm('Remove');
  expect(await screen.findByText('No answer. Nothing was removed.')).toBeInTheDocument();
  expect(screen.getByText(/accounts then stay on the server/)).toBeInTheDocument();
  expect(Http.error).not.toHaveBeenCalled();
  expect(editRow).not.toHaveBeenCalled();
  expect(
    screen.getByText(/^You can remove Fast \(VLESS 8001\) from Elora only\./)
  ).toBeInTheDocument();
  // the second click of a double click
  fireEvent.click(button('Remove from Elora only'));
  expect(button('Remove from Elora only')).toBeDisabled();
  await userEvent.click(tick('I understand that the accounts stay on the server'));
  await confirm('Remove from Elora only');

  await waitFor(() => expect(editRow).toHaveBeenCalled());
  const body = { ...settings, id: 1, password: '', removed_inbounds: [1001] };
  expect(put.mock.calls).toEqual([
    ['hosts/1', body],
    ['hosts/1', { ...body, elora_only: true }]
  ]);
});

test('another error closes the question and shows the reason', async () => {
  const { put } = openForm(row, { inbounds: [FAST] });
  await screen.findByRole('table');
  await userEvent.click(tick('Fast (VLESS 8001)'));
  await click('Save');
  const busy = refused(409, { code: 'busy', message: 'Try again.' });
  put.mockRejectedValueOnce(busy);
  await confirm('Remove');

  await waitFor(() => expect(Http.error).toHaveBeenCalledWith(busy));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(tick('Fast (VLESS 8001)')).not.toBeChecked();
});

test('an answer after the form was closed does not open it again', async () => {
  const { put, refrence, editRow, unmount } = openForm(row);
  let finish;
  put.mockReturnValue(new Promise((resolve) => (finish = resolve)));
  await click('Save');
  await waitFor(() => expect(put).toHaveBeenCalled());
  unmount();
  await act(async () => finish({ data: row }));

  expect(editRow).toHaveBeenCalledWith(row);
  expect(refrence.current.close).not.toHaveBeenCalled();
});

test('turning the host off asks with the numbers of its saved zone', async () => {
  const { put } = openForm(row, { inbounds: [FAST, SLOW] });
  expect(await screen.findByText('2 of 2 selected')).toBeInTheDocument();
  await chooseZone('France');
  expect(
    screen.getByText(/accounts of zone Germany will be removed from the server/)
  ).toHaveTextContent('those of zone France will be created');
  await userEvent.click(screen.getByRole('checkbox', { name: 'Host is on' }));
  await click('Save');

  expect(await screen.findByRole('dialog')).toHaveTextContent(
    'Turn off Old? This affects 2 inbounds and 1,240 active accounts'
  );
  await confirm('Turn off');
  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0][1]).toMatchObject({ enable: false, host_zone_id: 3 });
});

test('an API token has no username', async () => {
  const { post, field, fill } = openForm(row, { check: [listed()] });
  await userEvent.click(screen.getByRole('radio', { name: 'API token' }));
  expect(field('username')).toBeNull();
  // the saved password is no token
  await connect();
  expect(await screen.findByText('Enter the API token')).toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();
  fill('password', 'token');
  await connect();

  expect(post.mock.calls[0]).toEqual([
    CHECK,
    { ...settings, id: 1, username: 'api_token', password: 'token' },
    { quiet: true }
  ]);
});

test.each(['api_token', 'Bearer', ' API_Token '])(
  'a host with a token opens as such and keeps it: %s',
  async (username) => {
    const { put, field } = openForm({ ...row, username });
    expect(screen.getByRole('radio', { name: 'API token' })).toBeChecked();
    expect(field('username')).toBeNull();
    await click('Save');

    await waitFor(() => expect(put).toHaveBeenCalled());
    expect(put.mock.calls[0][1]).toMatchObject({ username: 'api_token', password: '' });
  }
);

test.each([
  ['domain', 'other.example.com'],
  ['port', '2096'],
  ['api_path', '/x'],
  ['username', 'root'],
  ['password', 'other'],
  ['master', () => userEvent.click(tick('Use HTTPS'))],
  [
    'sign_in',
    async (fill) => {
      await userEvent.click(screen.getByRole('radio', { name: 'API token' }));
      // the same one, so that only the way to sign in differs
      fill('password', 'token');
    }
  ]
])('after a change of %s new inbounds need another Connect', async (name, value) => {
  const { put, fill } = openForm(row, {
    inbounds: [FAST],
    check: [listed(found(1, 'a'), found(2, 'Two'), found(3, 'Three'))]
  });
  fill('password', 'token');
  await connect();
  await userEvent.click(tick('Two (VLESS 8002)'));
  if (typeof value === 'string') fill(name, value);
  else await value(fill);

  expect(
    screen.getByText('The connection changed. Connect again to tick new inbounds.')
  ).toBeInTheDocument();
  expect(tick('Three (VLESS 8003)')).toBeDisabled();
  expect(tick('Fast (VLESS 8001)')).toBeEnabled();
  await click('Save');
  await waitFor(() =>
    expect(Notification.danger).toHaveBeenCalledWith('Connect again before you save new inbounds')
  );
  expect(put).not.toHaveBeenCalled();
});

test('ticks survive another Connect, and what x-ui no longer has is not added', async () => {
  const failed = { data: { ok: false, steps: [], inbounds: [] } };
  const { put } = openForm(row, {
    inbounds: [FAST],
    check: [
      listed(found(1, 'a'), found(2, 'Two'), found(3, 'Three'), found(4, 'Four')),
      failed,
      listed(found(2, 'Two'), found(5, 'Five'))
    ]
  });
  await connect();
  await userEvent.click(tick('Two (VLESS 8002)'));
  type(nameOf('Two (VLESS 8002)'), 'My two');
  await userEvent.click(tick('Three (VLESS 8003)'));
  await connect();
  expect(tick('Three (VLESS 8003)')).toBeChecked();
  expect(screen.queryByText(/Missing in x-ui/)).not.toBeInTheDocument();

  await connect();
  expect(screen.queryByRole('checkbox', { name: 'Four (VLESS 8004)' })).not.toBeInTheDocument();
  expect(nameOf('Two (VLESS 8002)')).toHaveValue('My two');
  expect(tick('Fast (VLESS 8001)')).toBeChecked();
  expect(screen.getByText('Missing in x-ui, or cannot be read')).toBeInTheDocument();
  expect(screen.getByText('Missing in x-ui, will not be added')).toBeInTheDocument();
  await click('Save');

  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0][1].inbounds).toEqual([{ key: 2, remark: 'My two', flow: VISION }]);
  expect(put.mock.calls[0][1]).not.toHaveProperty('removed_inbounds');
});

test('another inbound under the same id is not ticked', async () => {
  const { fill } = openForm('', {
    check: [listed(found(1, 'One')), listed(found(1, 'Else', { port: 9000 }))]
  });
  fill('domain', 'a.example.com');
  fill('port', '2053');
  fill('password', 'typed');
  await connect();
  await userEvent.click(tick('One (VLESS 8001)'));
  await connect();

  expect(tick('Else (VLESS 9000)')).not.toBeChecked();
});

test('a copy ticks the inbounds with the same id, type and port', async () => {
  const form = openForm(
    { ...row, id: undefined, copy_of: 1, link_address: 'links.example.com' },
    {
      inbounds: [
        // the type in Elora may be an old, wrong one
        saved(1001, 1, 'My fast', { type: 'vmess' }),
        saved(1002, 2, 'Other port', { port: 1 }),
        saved(1003, 3, 'Other type', { protocol: 'trojan' })
      ],
      check: [listed(found(1, 'a'), found(2, 'Two'), found(3, 'Three'), found(4, 'Four'))]
    }
  );
  const { field, fill } = form;
  expect(field('name')).toHaveValue('Old copy');
  expect(field('port')).toHaveValue('2053');
  ['domain', 'ip', 'password', 'link_address'].forEach((name) =>
    expect(field(name)).toHaveValue('')
  );
  expect(field('enable')).not.toBeChecked();
  expect(screen.queryByText('Leave empty to keep the saved password')).not.toBeInTheDocument();
  fill('domain', 'new.example.com');
  fill('password', 'typed');
  await connect();

  expect(form.post.mock.calls[0][1].id).toBeUndefined();
  expect(screen.getByText('1 of 4 selected')).toBeInTheDocument();
  expect(nameOf('a (VLESS 8001)')).toHaveValue('My fast');
  expect(screen.getByText(/The host is off/)).toBeInTheDocument();
  expect(
    screen.getByText(
      'Links that may still lead to the old server, or have their own values, start hidden. Check them on the Inbounds page.'
    )
  ).toBeInTheDocument();
  await userEvent.click(tick('Four (VLESS 8004)'));
  await click('Save');

  await waitFor(() => expect(form.createRow).toHaveBeenCalled());
  const body = form.created()[0][1];
  expect(body).toMatchObject({ name: 'Old copy', domain: 'new.example.com', enable: false });
  expect(body.id).toBeUndefined();
  expect(body.inbounds).toEqual([
    { key: 1, remark: 'My fast', flow: null, copy_of: 1001 },
    { key: 4, remark: 'Four', flow: VISION }
  ]);
});

test('a host can be renamed when its inbounds cannot be loaded', async () => {
  const { put, fill } = openForm(row, { inbounds: null });
  expect(await screen.findByText(/could not be loaded/)).toBeInTheDocument();
  // saved inbounds would look like new ones
  expect(button('Connect')).toBeDisabled();
  expect(button('Try again')).toBeEnabled();
  fill('name', 'New');
  await click('Save');

  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0][1]).not.toHaveProperty('inbounds');
});

test('Connect shows the steps, sends the unsaved values and saves nothing', async () => {
  const REFUSED = 'panel.example.com refused port 2096.';
  const { post, put, field, fill, refrence } = openForm(row);
  let finish;
  post.mockReturnValue(new Promise((resolve) => (finish = resolve)));
  // the name is not needed to check a connection
  fill('name', '');
  fill('port', '2096');
  await waitFor(() => expect(button('Connect')).toBeEnabled());
  await click('Connect');

  expect(await screen.findByRole('progressbar', { name: 'Checking' })).toBeInTheDocument();
  await act(async () =>
    finish({
      data: { ok: false, steps: [{ key: 'port', status: 'fail', message: REFUSED }], inbounds: [] }
    })
  );
  expect(await screen.findByText(REFUSED)).toBeInTheDocument();
  expect(screen.getByText('Port: Failed')).toBeInTheDocument();
  expect(post.mock.calls).toEqual([
    [CHECK, { ...settings, name: '', port: '2096', id: 1, password: '' }, { quiet: true }]
  ]);
  expect(field('port')).toHaveValue('2096');
  expect(put).not.toHaveBeenCalled();
  expect(refrence.current.close).not.toHaveBeenCalled();
});

test('Connect marks the missing fields and does not send', async () => {
  const { post, fill } = openForm('');
  fill('domain', 'new.example.com');
  await connect();

  expect(await screen.findByText('Enter the password')).toBeInTheDocument();
  expect(screen.queryByText('Name is a required field')).not.toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();
});

test('a host whose ip the server leaves out can be saved', async () => {
  const { put, field } = openForm({ ...row, ip: null });
  expect(field('ip')).toHaveValue('');
  await click('Save');

  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0][1].ip).toBe('');
});

test('a host without a saved password says so and can still be renamed', async () => {
  const { put } = openForm({ ...row, has_password: false });
  expect(screen.getByText('No password saved')).toBeInTheDocument();
  await click('Save');

  await waitFor(() => expect(put).toHaveBeenCalled());
});

test.each(['panel.example.com', 'localhost', '192.0.2.1', '2001:db8::1', '[2001:db8::1]'])(
  'the panel address may be %s',
  async (domain) => {
    const { put } = openForm({ ...row, domain });
    await click('Save');
    await waitFor(() => expect(put).toHaveBeenCalled());
  }
);

const ADDRESS = 'Enter a host name or an IP address, without scheme or port';
const PORT = 'Port must be a whole number between 1 and 65535';
test.each([
  ['domain', 'https://panel.example.com', ADDRESS],
  ['domain', 'panel.example.com:2053', ADDRESS],
  ['link_address', 'a.example.com/x', ADDRESS],
  ['ip', 'panel.example.com', 'Is not in correct IP Address'],
  ['port', '0', PORT],
  ['port', '65536', PORT],
  ['port', '20.5', PORT],
  ['port', 'abc', PORT]
])('%s %s is refused', async (name, value, message) => {
  const { put, fill } = openForm(row);
  fill(name, value);
  await click('Save');

  expect(await screen.findByText(message)).toBeInTheDocument();
  expect(put).not.toHaveBeenCalled();
});

test.each([
  ['domain', 'b.example.com'],
  ['port', '2096'],
  ['api_path', '/x']
])('another %s is another server: nothing unsaved is kept from the first', async (name, value) => {
  const { put, fill } = openForm(row, {
    inbounds: [FAST],
    check: [
      listed(found(1, 'a'), found(2, 'Two'), found(3, 'Three')),
      listed(found(1, 'a'), found(2, 'Else', { flow: null }))
    ]
  });
  await connect();
  type(nameOf('Fast (VLESS 8001)'), 'Faster');
  await userEvent.click(tick('Two (VLESS 8002)'));
  type(nameOf('Two (VLESS 8002)'), 'My two');
  await userEvent.click(tick('Three (VLESS 8003)'));
  fill(name, value);
  await connect();

  expect(tick('Else (VLESS 8002)')).not.toBeChecked();
  expect(nameOf('Else (VLESS 8002)')).toHaveValue('Else');
  expect(screen.queryByText(/Missing in x-ui/)).not.toBeInTheDocument();
  await click('Save');
  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0][1].inbounds).toEqual([{ key: 1, remark: 'Faster', flow: VISION }]);
});

test('an answer for values that were changed meanwhile is dropped', async () => {
  const { post, fill } = openForm(row);
  let finish;
  post.mockReturnValue(new Promise((resolve) => (finish = resolve)));
  await waitFor(() => expect(button('Connect')).toBeEnabled());
  await click('Connect');
  await waitFor(() => expect(post).toHaveBeenCalled());
  fill('domain', 'b.example.com');
  await act(async () => finish(listed(found(2, 'Two'))));

  expect(screen.queryByRole('table')).not.toBeInTheDocument();
  expect(
    screen.getByText('The connection changed during the check. Connect again.')
  ).toBeInTheDocument();
  expect(button('Connect')).toBeEnabled();
  // also when the old value comes back
  fill('domain', 'panel.example.com');
  expect(screen.getByText('Connect to see the other inbounds in x-ui.')).toBeInTheDocument();
});

test('a row that was not touched takes the new name and flow of x-ui', async () => {
  openForm(row, {
    inbounds: [FAST],
    check: [
      listed(found(1, 'a'), found(2, 'Two'), found(3, 'Three')),
      listed(found(1, 'b'), found(2, 'New two', { flow: null }), found(3, 'New three'))
    ]
  });
  await connect();
  type(nameOf('Fast (VLESS 8001)'), 'Fast');
  await userEvent.click(tick('Three (VLESS 8003)'));
  type(nameOf('Three (VLESS 8003)'), 'My three');
  await connect();

  expect(nameOf('New two (VLESS 8002)')).toHaveValue('New two');
  expect(screen.getByRole('combobox', { name: 'Flow of New two (VLESS 8002)' })).toHaveValue('');
  expect(nameOf('Three (VLESS 8003)')).toHaveValue('My three');
  // Elora's own name
  expect(nameOf('Fast (VLESS 8001)')).toHaveValue('Fast');
});

test('the question cannot be closed while the save runs', async () => {
  const { put } = openForm(row, { inbounds: [FAST] });
  await screen.findByRole('table');
  await userEvent.click(tick('Fast (VLESS 8001)'));
  await click('Save');
  let fail;
  put.mockReturnValue(new Promise((_, reject) => (fail = reject)));
  await confirm('Remove');

  const dialog = within(screen.getByRole('dialog'));
  expect(dialog.getByRole('button', { name: 'Cancel' })).toBeDisabled();
  expect(dialog.getByRole('button', { name: 'close' })).toBeDisabled();
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  await act(async () =>
    fail(refused(409, { code: 'accounts_not_removed', message: 'No answer.' }))
  );
  expect(screen.getByText('No answer.')).toBeInTheDocument();
  expect(dialog.getByRole('button', { name: 'Cancel' })).toBeEnabled();
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
});

test('a failed save moves to the first wrong field', async () => {
  const { field, fill } = openForm(row, { inbounds: [FAST, SLOW] });
  await screen.findByRole('table');
  fill('port', '0');
  fill('link_address', 'a b');
  await click('Save');
  await waitFor(() => expect(field('port')).toHaveFocus());
  fill('port', '2053');
  await click('Save');
  await waitFor(() => expect(field('link_address')).toHaveFocus());

  fill('link_address', '');
  type(nameOf('Slow (VLESS 8002)'), '');
  await click('Save');
  await waitFor(() => expect(nameOf('Slow (VLESS 8002)')).toHaveFocus());
  button('Save').focus();
  await click('Save');
  await waitFor(() => expect(nameOf('Slow (VLESS 8002)')).toHaveFocus());
});

test('a failed save moves to a zone that was not chosen', async () => {
  const { fill } = openForm('');
  fill('name', 'New');
  await click('Save');
  await waitFor(() =>
    expect(document.querySelector('#mui-component-select-host_zone_id')).toHaveFocus()
  );
});

test('another way to sign in empties the password', async () => {
  const { field, fill } = openForm(row);
  fill('password', 'typed');
  await userEvent.click(screen.getByRole('radio', { name: 'API token' }));
  expect(field('password')).toHaveValue('');
  expect(screen.getByRole('radio', { name: 'API token' })).toBeChecked();
  fill('password', 'token');
  await userEvent.click(screen.getByRole('radio', { name: 'Username and password' }));
  expect(field('password')).toHaveValue('');
});

test('a second click while a save runs sends nothing', async () => {
  const { put } = openForm(row);
  put.mockReturnValue(new Promise(() => {}));
  const save = button('Save');
  fireEvent.click(save);
  fireEvent.click(save);
  await waitFor(() => expect(save).toBeDisabled());
  fireEvent.submit(save.closest('form'));
  await act(async () => {});

  expect(put).toHaveBeenCalledTimes(1);
});

test('typing in a row or in the form does not draw the other rows', async () => {
  const { fill } = openForm(row, {
    check: [listed(found(1, 'One'), found(2, 'Two', { internal_only: true }))]
  });
  await connect();
  await userEvent.click(tick('One (VLESS 8001)'));
  expect(mockDrawn.length).toBeGreaterThan(0);
  mockDrawn = [];
  type(nameOf('One (VLESS 8001)'), 'My one');
  fill('name', 'New');

  expect(nameOf('One (VLESS 8001)')).toHaveValue('My one');
  expect(mockDrawn).toEqual([]);
});

test('Enter in a connection field connects first, and saves when connected', async () => {
  const { post, put, field } = openForm(row, { check: [listed()] });
  await waitFor(() => expect(button('Connect')).toBeEnabled());
  await userEvent.type(field('port'), '{Enter}');
  expect(await screen.findByText(/x-ui has no inbounds/)).toBeInTheDocument();
  expect(post).toHaveBeenCalledTimes(1);
  expect(put).not.toHaveBeenCalled();

  await userEvent.type(field('port'), '{Enter}');
  await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
  expect(post).toHaveBeenCalledTimes(1);
});

test('Enter in another field saves', async () => {
  const { post, put, field } = openForm(row);
  await userEvent.type(field('name'), '{Enter}');
  await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
  expect(post).not.toHaveBeenCalled();
});

test('a refused Connect shows what is wrong', async () => {
  const { post } = openForm(row);
  post.mockRejectedValue(
    refused(422, [
      { loc: ['body', 'port'], msg: 'is too high', input: 'private' },
      { loc: ['body', 'domain'], msg: 'is not valid' }
    ])
  );
  await connect();
  expect(await screen.findByText('port is too high. domain is not valid')).toBeInTheDocument();
});

const STAY_ON = 'Accounts on the old server stay on. Turn the host off first if they should stop.';
test('another address of a host that is on: its accounts stay on the old server', async () => {
  const { fill, unmount } = openForm(row);
  expect(screen.queryByText(STAY_ON)).not.toBeInTheDocument();
  fill('domain', 'b.example.com');
  expect(screen.getByText(STAY_ON)).toBeInTheDocument();
  fill('domain', 'panel.example.com');
  expect(screen.queryByText(STAY_ON)).not.toBeInTheDocument();
  unmount();

  openForm({ ...row, enable: false }).fill('domain', 'b.example.com');
  expect(screen.queryByText(/^Accounts on the old server/)).not.toBeInTheDocument();
});

test('another address while the host is still turning off', async () => {
  const { fill } = openForm({ ...row, enable: false, accounts_off: 'pending' });
  const note =
    'Accounts on the old server may stay on. Wait until the host says Off, then change the address.';
  expect(screen.queryByText(note)).not.toBeInTheDocument();
  fill('domain', 'b.example.com');
  expect(screen.getByText(note)).toBeInTheDocument();
  expect(screen.queryByText(STAY_ON)).not.toBeInTheDocument();
});

test('the note about the old server needs an old address', async () => {
  const { fill } = openForm({ ...row, domain: null });
  fill('domain', 'b.example.com');
  expect(screen.queryByText(STAY_ON)).not.toBeInTheDocument();
});

test('a saved inbound without a name that did not change is not marked', async () => {
  openForm(row, { inbounds: [saved(1001, 1, null), SLOW] });
  const name = await screen.findByLabelText(/^Name of .*8002/);
  fireEvent.change(name, { target: { value: '' } });
  await click('Save');

  expect(await screen.findAllByText('Enter a name')).toHaveLength(1);
  await waitFor(() => expect(name).toHaveFocus());
});
