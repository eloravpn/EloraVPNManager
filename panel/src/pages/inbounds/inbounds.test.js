import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Notification from 'components/toast';
import { host, inbound, link, second } from './testing/data';
import { action, choose, click, field, fill, openPage } from './testing/page';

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
    expect(screen.getByText(/^x-ui now has trojan under this ID/)).toBeInTheDocument();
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
  fill('remark', 'Renamed');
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
  fill('remark', 'New');
  fill('key', '9');
  await choose('host_id', 'Germany');
  await click('Save');

  await waitFor(() => expect(post).toHaveBeenCalled());
  expect(post.mock.calls[0]).toEqual([
    'inbounds',
    { remark: 'New', host_id: 1, key: '9', type: 'vless', flow: null, enable: true }
  ]);
  expect(await screen.findByText('New')).toBeInTheDocument();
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

test.each([
  [0, 'Delete "Main"? This can\'t be undone.'],
  [
    1,
    'Delete "Main"? Its link is deleted too, and customers no longer get it. This can\'t be undone.'
  ],
  [
    2,
    'Delete "Main"? Its 2 links are deleted too, and customers no longer get them. This can\'t be undone.'
  ]
])('deleting an inbound with %i links says what customers lose', async (count, text) => {
  const { delete: remove } = await openPage([
    { ...inbound, links: [link, { ...link, id: 12 }].slice(0, count) }
  ]);
  await action(3, 'Delete');
  expect(within(await screen.findByRole('dialog')).getByText(text)).toBeInTheDocument();
  await click('Delete');
  await waitFor(() => expect(remove).toHaveBeenCalledWith('inbounds/3'));
});

test('the next page and the filters are sent to the server', async () => {
  window.matchMedia = () => ({ matches: true, addListener() {}, removeListener() {} });
  const many = Array.from({ length: 11 }, (_, i) => ({
    ...inbound,
    id: i + 1,
    remark: `Inbound ${i + 1}`
  }));
  const { get } = await openPage(many);
  // only this part of the page: searches by role are slow in a full list
  const part = (selector) => within(document.querySelector(selector));
  const lastParams = () =>
    get.mock.calls.filter(([url, config]) => url === 'inbounds' && config).pop()[1].params;
  await waitFor(() => expect(lastParams()).toMatchObject({ offset: 0, limit: 10 }));
  await screen.findByText('Inbound 10');

  await click('Go to next page', part('.MuiTablePagination-root'));
  expect(await screen.findByText('Inbound 11')).toBeInTheDocument();
  expect(screen.queryByText('Inbound 10')).not.toBeInTheDocument();
  expect(lastParams()).toMatchObject({ offset: 10, limit: 10 });

  await choose('host_id', 'Germany');
  await waitFor(() => expect(lastParams()).toMatchObject({ offset: 0, host_id: 1 }));

  await click('Filters');
  await screen.findByText('Apply filters');
  const drawer = part('.MuiDrawer-paper');
  await userEvent.click(drawer.getByRole('radio', { name: 'Disable' }));
  await click('Apply filters', drawer);
  await waitFor(() => expect(lastParams()).toMatchObject({ host_id: 1, enable: 0 }));
});
