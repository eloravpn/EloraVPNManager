import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import dayjs from 'dayjs';
import { MemoryRouter } from 'react-router-dom';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import groups from 'layout/MenuConfig';
import Hosts from 'pages/hosts';
import AppRoutes from 'routes';
import Inbounds from '.';
import { hostContact, inboundState, linkState } from './state';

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

const host = {
  id: 1,
  name: 'Germany',
  enable: true,
  last_contact_at: '2026-12-24T10:00:00',
  last_error: null
};
const texts = {
  domain: 'label',
  host: 'cdn.example.com',
  sni: 'sni.example.com',
  address: 'de.example.com',
  path: '/ws',
  pbk: '',
  sid: '',
  spx: ''
};
const link = {
  id: 11,
  inbound_id: 3,
  remark: 'Fast',
  port: 443,
  ...texts,
  alpns: ['h2'],
  enable: true,
  develop: false,
  network: 'ws',
  finger_print: 'chrome',
  security: 'tls',
  type: 'vless',
  pinned: true,
  preview: 'vless://sample@de.example.com:443#Fast',
  created_at: '2026-12-01T10:00:00',
  modified_at: '2026-12-01T10:00:00'
};
const inbound = {
  id: 3,
  remark: 'Main',
  host_id: 1,
  host,
  key: 7,
  type: 'trojan',
  protocol: 'vless',
  flow: 'xtls-rprx-vision',
  enable: true,
  port: 8443,
  network: 'tcp',
  security: 'reality',
  x_ui_state: 'ok',
  missing_since: null,
  other_protocol: null,
  links: [link],
  created_at: '2026-12-01T10:00:00',
  modified_at: '2026-12-01T10:00:00'
};
const second = { ...inbound, id: 4, remark: 'Second', key: 8, links: [] };

beforeAll(() => {
  window.appConfig = { BASE_PREFIX: 'elora' };
  window.IntersectionObserver = class {
    observe() {}
    disconnect() {}
  };
});
afterEach(() => {
  delete window.matchMedia;
});

/** A small server: `inbounds` is what it holds now. */
const serve = (inbounds, hosts = [host]) => {
  const server = { inbounds };
  const lists = {
    hosts: () => ({ hosts, total: hosts.length }),
    'host-zones': () => ({ host_zones: [], total: 0 }),
    inbounds: ({ offset = 0, limit } = {}) => ({
      inbounds: server.inbounds.slice(offset, limit && offset + limit),
      total: server.inbounds.length
    })
  };
  server.get = jest.fn((url, { params } = {}) => {
    const one = url.match(/^inbounds\/(\d+)$/);
    return Promise.resolve({
      data: one ? server.inbounds.find((i) => i.id === +one[1]) : lists[url](params)
    });
  });
  ['post', 'put', 'delete'].forEach((method) => {
    server[method] = jest.fn().mockResolvedValue({ data: {} });
  });
  HttpService.mockReturnValue(server);
  return server;
};

const openPage = async (inbounds) => {
  const server = serve(inbounds);
  const { unmount } = render(
    <MemoryRouter>
      <Inbounds />
    </MemoryRouter>
  );
  await screen.findByText(inbounds[0].remark);
  return Object.assign(server, { unmount });
};

const click = (name, box = screen) => userEvent.click(box.getByRole('button', { name }));
const action = async (id, name) => {
  await click(`Actions for #${id}`);
  await userEvent.click(await screen.findByRole('menuitem', { name }));
};
// the last one: the page has a filter with the name of a form field
const field = (name) => [...document.querySelectorAll(`input[name="${name}"]`)].pop() ?? null;
const fill = async (name, value) => {
  await userEvent.clear(field(name));
  if (value) await userEvent.type(field(name), value);
};
const choose = async (name, option) => {
  await userEvent.click(field(name).parentElement.querySelector('[role]'));
  await userEvent.click(await screen.findByRole('option', { name: option }));
};
// a dialog is hidden from roles until the one above it has closed
const reachable = (name, dialog) =>
  within(dialog).findByRole('button', { name }, { timeout: 5000 });
const openLinks = async (id = 3) => {
  await action(id, 'Links');
  return screen.findByRole('dialog');
};

describe('x-ui state', () => {
  const failed = { ...host, last_error: 'x-ui did not answer.' };
  test.each([
    [
      'a host that is off',
      { host: { ...failed, enable: false }, x_ui_state: 'missing' },
      { text: 'Host is off', color: 'default', note: '' }
    ],
    [
      'missing',
      { host: failed, x_ui_state: 'missing', missing_since: '2026-12-24T10:00:00' },
      {
        text: 'Missing in x-ui',
        color: 'error',
        note: 'Not found since 1405/10/3 13:30. Accounts are not changed.'
      }
    ],
    [
      'another type',
      { host: failed, x_ui_state: 'other_type', other_protocol: 'trojan' },
      {
        text: 'Other type in x-ui',
        color: 'error',
        note: 'x-ui now has trojan under this id. Accounts are not changed. To use it, remove this inbound and add it again.'
      }
    ],
    [
      'a host that does not answer',
      { host: failed, x_ui_state: 'ok' },
      {
        text: 'Not reached',
        color: 'warning',
        note: 'Since 1405/10/3 13:30. x-ui did not answer.'
      }
    ],
    [
      'a host that never answered',
      { host: { ...failed, last_contact_at: null }, x_ui_state: 'not_read' },
      { text: 'Not reached', color: 'warning', note: 'x-ui did not answer.' }
    ],
    ['not read', { x_ui_state: 'not_read' }, { text: 'Not read yet', color: 'default', note: '' }],
    ['off', { x_ui_state: 'off' }, { text: 'Off in x-ui', color: 'warning', note: '' }],
    [
      'ok, with another type typed by hand',
      {},
      {
        text: 'OK',
        color: 'success',
        note: 'Entered as trojan, x-ui says vless.'
      }
    ],
    ['ok', { type: 'vless' }, { text: 'OK', color: 'success', note: '' }]
  ])('%s', (_, change, expected) => {
    expect(inboundState({ ...inbound, ...change })).toEqual(expected);
  });
});

test('last contact with a host', () => {
  const at = (minutes, last_error = null) =>
    hostContact({
      last_contact_at: dayjs().subtract(minutes, 'minute').toISOString().slice(0, -1),
      last_error
    }).text;
  expect(at(0)).toBe('Just now');
  // the clocks differ a little
  expect(at(-2)).toBe('Just now');
  expect(at(1)).toBe('1 min ago');
  expect(at(60)).toBe('1 h ago');
  expect(at(24 * 60)).toBe('1 day ago');
  expect(at(49 * 60)).toBe('2 days ago');

  expect(hostContact({ last_contact_at: null, last_error: null })).toEqual({
    text: 'Never',
    color: 'default',
    note: ''
  });
  expect(hostContact({ last_contact_at: null, last_error: 'Wrong password' })).toEqual({
    text: 'Never',
    color: 'warning',
    note: 'Wrong password'
  });
  expect(hostContact({ ...host, last_error: 'Wrong password' })).toEqual({
    text: 'Not reached since 1405/10/3 13:30',
    color: 'warning',
    note: 'Wrong password'
  });
});

test('a link is shown only when it, its inbound and its host are on', () => {
  const text = (change, row = inbound) => linkState({ ...link, ...change }, row).text;
  expect(text({})).toBe('Shown');
  expect(text({ develop: null })).toBe('Shown');
  expect(text({ develop: true })).toBe('Test only');
  expect(text({ enable: null })).toBe('Not shown: link is off');
  expect(text({}, { ...inbound, enable: false })).toBe('Not shown: accounts are off');
  expect(text({}, { ...inbound, host: { ...host, enable: false } })).toBe('Not shown: host is off');
});

describe.each([
  ['phone', false],
  ['desktop', true]
])('%s list', (_, matches) => {
  test('shows the state in words and the number of links', async () => {
    window.matchMedia = () => ({ matches, addListener() {}, removeListener() {} });
    await openPage([
      { ...inbound, links: [link, { ...link, id: 12, develop: true }, { ...link, id: 13 }] },
      { ...second, x_ui_state: 'other_type', other_protocol: 'trojan', links: [link] }
    ]);
    expect(screen.getByText('2 of 3 shown')).toBeInTheDocument();
    expect(screen.getByText('OK')).toBeInTheDocument();
    expect(screen.getByText('Entered as trojan, x-ui says vless.')).toBeInTheDocument();
    expect(screen.getByText('Other type in x-ui')).toBeInTheDocument();
    expect(screen.getByText(/^x-ui now has trojan under this id/)).toBeInTheDocument();
    expect(screen.getAllByText('Germany')).toHaveLength(2);
    ['vless', 'tcp', 'reality', '8443'].forEach((text) =>
      expect(screen.getAllByText(text)).toHaveLength(2)
    );

    await userEvent.click(
      screen.getAllByRole(matches ? 'menuitem' : 'button', { name: /^Actions/ })[0]
    );
    const menu = await screen.findByRole('menu');
    expect(
      within(menu)
        .getAllByRole('menuitem')
        .map((item) => item.querySelector('.MuiListItemText-root').textContent)
    ).toEqual(['Links', 'Edit', 'Delete clients', 'Delete']);
  });
});

test('editing an inbound sends its own fields, with the hidden type', async () => {
  const { put } = await openPage([inbound]);
  put.mockResolvedValue({ data: { ...inbound, remark: 'Renamed' } });
  await action(3, 'Edit');
  await screen.findByText('Edit inbound');
  await waitFor(() => expect(field('host_id')).toBeInTheDocument());
  expect(field('type')).toBeNull();
  await fill('remark', 'Renamed');
  await click('Save');

  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0]).toEqual([
    'inbounds/3',
    {
      id: 3,
      remark: 'Renamed',
      host_id: 1,
      key: 7,
      type: 'trojan',
      flow: 'xtls-rprx-vision',
      enable: true
    }
  ]);
  expect(await screen.findByText('Renamed')).toBeInTheDocument();
});

test('the type can be changed until x-ui has been read', async () => {
  const { put } = await openPage([{ ...inbound, x_ui_state: 'not_read', flow: null }]);
  await action(3, 'Edit');
  await waitFor(() => expect(field('host_id')).toBeInTheDocument());
  await choose('type', 'VMESS');
  await click('Save');

  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0][1]).toMatchObject({ type: 'vmess', flow: null });
});

test('a new inbound', async () => {
  const { post } = await openPage([inbound]);
  post.mockResolvedValue({ data: { ...second, remark: 'New' } });
  await click('New inbound');
  await waitFor(() => expect(field('host_id')).toBeInTheDocument());
  await fill('remark', 'New');
  await fill('key', '9');
  await choose('host_id', 'Germany');
  await click('Save');

  await waitFor(() => expect(post).toHaveBeenCalled());
  expect(post.mock.calls[0]).toEqual([
    'inbounds',
    { remark: 'New', host_id: 1, key: '9', type: 'vless', flow: null, enable: true }
  ]);
  expect(await screen.findByText('New')).toBeInTheDocument();
});

test('the links of an inbound, and their problems in words', async () => {
  await openPage([
    {
      ...inbound,
      links: [
        link,
        { ...link, id: 12, remark: 'Old', type: 'trojan', develop: true },
        { ...link, id: 13, remark: null, address: null, preview: null, enable: false }
      ]
    }
  ]);
  const dialog = await openLinks();
  expect(
    within(dialog).getByRole('heading', { name: /Links: Germany \/ Main/ })
  ).toBeInTheDocument();
  const [fast, old, broken] = within(dialog)
    .getAllByRole('listitem')
    .map((item) => within(item));
  const warning = 'Does not work today: sent to customers as VLESS.';

  expect(fast.getByText('Shown')).toBeInTheDocument();
  expect(fast.getByText('de.example.com:443 · ws · tls')).toBeInTheDocument();
  expect(fast.getByText(link.preview)).toBeInTheDocument();
  expect(fast.queryByText(warning)).not.toBeInTheDocument();
  expect(old.getByText('Test only')).toBeInTheDocument();
  expect(old.getByText(warning)).toBeInTheDocument();
  expect(broken.getByText('Not shown: link is off')).toBeInTheDocument();
  expect(broken.getByText('No Name')).toBeInTheDocument();
  expect(broken.getByText('No address:443 · ws · tls')).toBeInTheDocument();
  expect(broken.getByText('This link cannot be written. Check its settings.')).toBeInTheDocument();
  expect(broken.queryByRole('button', { name: /^Copy sample/ })).not.toBeInTheDocument();
});

test('a new link belongs to the open inbound, and the row counts it', async () => {
  const server = await openPage([inbound]);
  const created = { ...link, id: 12, remark: 'New', develop: true };
  server.post.mockImplementation(async () => {
    server.inbounds = [{ ...inbound, links: [link, created] }];
    return { data: created };
  });
  const dialog = await openLinks();
  await click('New link', within(dialog));
  await waitFor(() => expect(field('inbound_id')).toHaveValue('3'));
  await fill('remark', 'New');
  await fill('port', '443');
  await fill('address', 'de.example.com');
  await click('Save');

  await waitFor(() => expect(server.post).toHaveBeenCalled());
  expect(server.post.mock.calls[0]).toEqual([
    'inbound-links',
    {
      remark: 'New',
      inbound_id: 3,
      port: '443',
      domain: '',
      host: '',
      sni: '',
      address: 'de.example.com',
      path: '',
      pbk: '',
      sid: '',
      spx: '',
      alpns: [],
      enable: true,
      develop: false,
      network: 'ws',
      finger_print: 'none',
      security: 'tls',
      type: 'vless'
    }
  ]);
  expect(await within(dialog).findByText('New')).toBeInTheDocument();
  expect(screen.getByText('1 of 2 shown')).toBeInTheDocument();
});

const linkFields = {
  id: 11,
  inbound_id: 3,
  remark: 'Fast',
  port: 443,
  ...texts,
  alpns: ['h2'],
  enable: true,
  develop: false,
  network: 'ws',
  finger_print: 'chrome',
  security: 'tls',
  type: 'vless'
};

test('a link moves to another inbound with all its fields, and both rows follow', async () => {
  const server = await openPage([inbound, second]);
  server.put.mockImplementation(async (url, values) => {
    const moved = { ...link, ...values };
    server.inbounds = [
      { ...inbound, links: [] },
      { ...second, links: [moved, { ...moved, id: 12, develop: true }] }
    ];
    return { data: moved };
  });
  const dialog = await openLinks();
  await click('Edit Fast', within(dialog));
  await waitFor(() => expect(field('inbound_id')).toHaveValue('3'));
  expect(screen.getByLabelText('Search label')).toHaveValue('label');
  await choose('inbound_id', 'Germany: Second');
  await click('Save');

  await waitFor(() => expect(server.put).toHaveBeenCalled());
  expect(server.put.mock.calls[0]).toEqual(['inbound-links/11', { ...linkFields, inbound_id: 4 }]);
  expect(await within(dialog).findByText(/^No links yet/)).toBeInTheDocument();
  expect(screen.getByText('1 of 2 shown')).toBeInTheDocument();
});

test('an old link with empty values can be saved', async () => {
  const empty = Object.fromEntries(Object.keys(texts).map((name) => [name, null]));
  const { put } = await openPage([
    { ...inbound, links: [{ ...link, ...empty, alpns: null, enable: null, develop: null }] }
  ]);
  put.mockResolvedValue({ data: link });
  const dialog = await openLinks();
  await click('Edit Fast', within(dialog));
  await waitFor(() => expect(field('inbound_id')).toHaveValue('3'));
  await click('Save');

  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0][1]).toEqual({
    ...linkFields,
    ...Object.fromEntries(Object.keys(texts).map((name) => [name, ''])),
    alpns: null,
    enable: false,
    develop: false
  });
});

test('duplicating and deleting a link', async () => {
  const server = await openPage([inbound]);
  const clone = { ...link, id: 12, remark: 'Fast Clone', develop: true };
  server.post.mockImplementation(async () => {
    server.inbounds = [{ ...inbound, links: [link, clone] }];
    return { data: clone };
  });
  server.delete.mockImplementation(async () => {
    server.inbounds = [{ ...inbound, links: [clone] }];
    return { data: {} };
  });
  const dialog = await openLinks();
  await click('Duplicate Fast', within(dialog));
  await screen.findByText('Make a duplicate of "Fast"?');
  await click('Confirm');
  expect(await within(dialog).findByText('Fast Clone')).toBeInTheDocument();
  expect(server.post).toHaveBeenCalledWith('inbound-links/11/copy');
  expect(screen.getByText('1 of 2 shown')).toBeInTheDocument();

  await userEvent.click(await reachable('Delete Fast', dialog));
  await screen.findByText('Delete "Fast"? This can\'t be undone.');
  await click('Delete', within(screen.getAllByRole('dialog').pop()));
  await waitFor(() => expect(within(dialog).queryByText('Fast')).not.toBeInTheDocument());
  expect(server.delete).toHaveBeenCalledWith('inbound-links/11');
  expect(screen.getByText('0 of 1 shown')).toBeInTheDocument();
});

test('a link that could not be deleted stays, with the reason', async () => {
  const { delete: remove } = await openPage([inbound]);
  const error = new Error('down');
  remove.mockRejectedValue(error);
  const dialog = await openLinks();
  await click('Delete Fast', within(dialog));
  await screen.findByText('Delete "Fast"? This can\'t be undone.');
  await click('Delete', within(screen.getAllByRole('dialog').pop()));

  await waitFor(() => expect(Http.error).toHaveBeenCalledWith(error));
  expect(within(dialog).getByText('Fast')).toBeInTheDocument();
});

test('copying the sample link says whether it worked', async () => {
  await openPage([inbound]);
  const dialog = await openLinks();
  const copy = () => click('Copy sample link of Fast', within(dialog));
  const setClipboard = (value) =>
    Object.defineProperty(window.navigator, 'clipboard', { value, configurable: true });

  const writeText = jest.fn().mockResolvedValue();
  setClipboard({ writeText });
  await copy();
  await waitFor(() => expect(Notification.success).toHaveBeenCalledWith('Link copied'));
  expect(writeText).toHaveBeenCalledWith(link.preview);
  expect(Notification.danger).not.toHaveBeenCalled();

  // http pages have no clipboard
  setClipboard(undefined);
  await copy();
  await waitFor(() =>
    expect(Notification.danger).toHaveBeenCalledWith('Could not copy the link. Select it by hand.')
  );
});

test.each([
  [
    { result: 'ERROR', message: 'Failed to delete all clients in this inbound' },
    'Failed to delete all clients in this inbound'
  ],
  [{ result: 'ERROR', message: '' }, 'The clients could not be deleted']
])(
  'clients that x-ui did not delete are reported, and the dialog stays (%#)',
  async (data, shown) => {
    const { post } = await openPage([inbound]);
    post.mockResolvedValue({ data });
    await action(3, 'Delete clients');
    await click('Delete', within(await screen.findByRole('dialog')));

    await waitFor(() => expect(Notification.danger).toHaveBeenCalledWith(shown));
    expect(post).toHaveBeenCalledWith('middleware/inbounds/3/delete-all-clients');
    // a closing dialog leaves the page only after its transition
    await new Promise((resolve) => setTimeout(resolve, 500));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  }
);

test('the dialog closes when the clients were deleted', async () => {
  const { post } = await openPage([inbound]);
  post.mockResolvedValue({ data: { result: 'SUCCESS' } });
  await action(3, 'Delete clients');
  await click('Delete', within(await screen.findByRole('dialog')));

  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(Notification.danger).not.toHaveBeenCalled();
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

test('the next page and the filters are sent to the server', async () => {
  window.matchMedia = () => ({ matches: true, addListener() {}, removeListener() {} });
  const many = Array.from({ length: 11 }, (_, i) => ({
    ...inbound,
    id: i + 1,
    remark: `Inbound ${i + 1}`
  }));
  const { get } = await openPage(many);
  const lastParams = () =>
    get.mock.calls.filter(([url, config]) => url === 'inbounds' && config).pop()[1].params;
  await waitFor(() => expect(lastParams()).toMatchObject({ offset: 0, limit: 10 }));
  await screen.findByText('Inbound 10');

  await click('Go to next page');
  expect(await screen.findByText('Inbound 11')).toBeInTheDocument();
  expect(screen.queryByText('Inbound 10')).not.toBeInTheDocument();
  expect(lastParams()).toMatchObject({ offset: 10, limit: 10 });

  await choose('host_id', 'Germany');
  await waitFor(() => expect(lastParams()).toMatchObject({ offset: 0, host_id: 1 }));

  await click('Filters');
  await userEvent.click(await screen.findByRole('radio', { name: 'Disable' }));
  await click('Apply filters');
  await waitFor(() => expect(lastParams()).toMatchObject({ host_id: 1, enable: 0 }));
});

test('a refused link stays in the form', async () => {
  const { put } = await openPage([inbound]);
  const error = { response: { status: 422 } };
  put.mockRejectedValue(error);
  const dialog = await openLinks();
  await click('Edit Fast', within(dialog));
  await waitFor(() => expect(field('inbound_id')).toHaveValue('3'));
  await fill('remark', 'Typed');
  await click('Save');

  await waitFor(() => expect(Http.error).toHaveBeenCalledWith(error));
  // a closing form leaves the page only after its transition
  await new Promise((resolve) => setTimeout(resolve, 500));
  expect(field('remark')).toHaveValue('Typed');
  expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled();
});

test('a saved link cannot be saved again while its form closes', async () => {
  const { post } = await openPage([inbound]);
  post.mockResolvedValue({ data: link });
  const dialog = await openLinks();
  await click('New link', within(dialog));
  await waitFor(() => expect(field('inbound_id')).toHaveValue('3'));
  await fill('remark', 'New');
  await fill('port', '443');
  const button = screen.getByRole('button', { name: 'Save' });
  await userEvent.click(button);
  await waitFor(() => expect(Http.success).toHaveBeenCalled());
  expect(button).toBeDisabled();

  // opened again, it is a new form
  await userEvent.click(await reachable('New link', dialog));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled());
  expect(field('remark')).toHaveValue('');
});

test('texts longer than their columns are refused', async () => {
  const { put } = await openPage([
    { ...inbound, links: [{ ...link, address: 'a'.repeat(129), path: 'p'.repeat(401) }] }
  ]);
  const dialog = await openLinks();
  await click('Edit Fast', within(dialog));
  await waitFor(() => expect(field('inbound_id')).toHaveValue('3'));
  await click('Save');

  expect(await screen.findByText('Address must be at most 128 characters')).toBeInTheDocument();
  expect(screen.getByText('Path must be at most 400 characters')).toBeInTheDocument();
  expect(put).not.toHaveBeenCalled();
});

test('an inbound without a name says so', async () => {
  await openPage([second, { ...inbound, remark: null }]);
  const dialog = await openLinks();
  expect(within(dialog).getByRole('heading', { name: /Links: Germany \/ No Name/ })).toBeVisible();
  await click('New link', within(dialog));
  expect(await screen.findByText('Germany: No Name')).toBeInTheDocument();
});

const UNREAD = 'Saved, but the list could not be refreshed. Refresh the page.';

test('one inbound that cannot be read again does not hold back the other', async () => {
  const server = await openPage([inbound, second]);
  server.put.mockResolvedValue({ data: { ...link, inbound_id: 4 } });
  const dialog = await openLinks();
  await click('Edit Fast', within(dialog));
  await waitFor(() => expect(field('inbound_id')).toHaveValue('3'));
  server.get.mockImplementation((url) =>
    url === 'inbounds/3'
      ? Promise.reject(new Error('down'))
      : Promise.resolve({ data: { ...second, links: [link, { ...link, id: 12, develop: true }] } })
  );
  await click('Save');

  expect(await screen.findByText('1 of 2 shown')).toBeInTheDocument();
  expect(Notification.danger.mock.calls).toEqual([[UNREAD]]);
  expect(Http.error).not.toHaveBeenCalled();
});

test('leaving the page before an answer is not an error', async () => {
  let finish;
  const wait = () => new Promise((resolve) => (finish = resolve));
  const { post } = serve([], [host]);
  const hostsPage = render(<Hosts />);
  await screen.findByText('Germany');
  post.mockImplementation(wait);
  await action(1, 'Refresh');
  hostsPage.unmount();
  await act(async () => finish({ data: host }));
  expect(Notification.success).toHaveBeenCalledWith('Germany was refreshed');

  // while a link is deleted, and while its inbound is read again
  for (const step of ['delete', 'get']) {
    const server = await openPage([inbound]);
    const dialog = await openLinks();
    await click('Delete Fast', within(dialog));
    await screen.findByText('Delete "Fast"? This can\'t be undone.');
    server[step].mockImplementation(wait);
    await click('Delete', within(screen.getAllByRole('dialog').pop()));
    await waitFor(() => expect(server[step]).toHaveBeenCalled());
    server.unmount();
    await act(async () => finish({ data: inbound }));
  }
  expect(Http.error).not.toHaveBeenCalled();
  expect(Notification.danger).not.toHaveBeenCalled();
});
