import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import Notification from 'components/toast';
import Hosts from 'pages/hosts';
import Inbounds from '.';
import { accountsState, hostAccounts } from './state';
import { host, inbound } from './testing/data';
import { action, click, field, fill, openPage, serve } from './testing/page';

jest.mock('axios', () => ({}));
jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('components/toast', () => ({
  __esModule: true,
  default: { success: jest.fn(), danger: jest.fn() }
}));

const MAY_WORK = 'Off, accounts may still work on the server';
const off = { ...host, enable: false };
const refused = (code, message) => ({
  response: { status: 409, data: { detail: { code, message } } }
});
const NOT_REMOVED = refused('accounts_not_removed', 'The server was not reached.');
const dialog = async () => within(await screen.findByRole('dialog'));
const gone = () => waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
const menu = async (id) => {
  await userEvent.click(await screen.findByLabelText(`Actions for #${id}`));
  const items = within(await screen.findByRole('menu')).getAllByRole('menuitem');
  const names = items.map((item) => item.querySelector('.MuiListItemText-root').textContent);
  await userEvent.keyboard('{Escape}');
  await waitFor(() => expect(screen.queryByRole('menu')).not.toBeInTheDocument());
  return names;
};
const loads = (get, name) => get.mock.calls.filter(([url]) => url === name).length;
const openHosts = async (row) => {
  const server = serve([], [row]);
  render(<Hosts />);
  await screen.findByText('Germany');
  return server;
};

test.each([
  ['On', true, host, null],
  ['Turning off', false, host, 'pending'],
  ['Turning off', true, off, 'pending'],
  [MAY_WORK, false, host, null],
  [MAY_WORK, true, off, null],
  ['Off: host is off', true, off, 'done'],
  ['Off', false, off, 'done'],
  ['Off', false, host, 'done']
])('an inbound shows "%s"', (text, enable, itsHost, accounts_off) => {
  expect(accountsState({ enable, host: itsHost, accounts_off }).text).toBe(text);
});

test.each([
  ['On', true, null],
  // one of its inbounds: the host's own switch is on
  ['On', true, 'pending'],
  ['Off', false, null],
  ['Turning off', false, 'pending'],
  [MAY_WORK, false, 'unknown']
])('a host shows "%s"', (text, enable, accounts_off) => {
  expect(hostAccounts({ enable, accounts_off }).text).toBe(text);
});

test('an inbound that may still work is turned off on the server after a question', async () => {
  const { get, post, inbounds } = await openPage([{ ...inbound, enable: false }]);
  expect(screen.getByText(MAY_WORK)).toBeInTheDocument();
  const before = loads(get, 'inbounds');

  await action(3, 'Turn off on the server');
  const question = await dialog();
  expect(
    question.getByText(
      'Turn off the accounts of "Main" on the server? Connections with them stop working.'
    )
  ).toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();
  inbounds.length = 0;
  await click('Turn off');

  await gone();
  expect(post.mock.calls).toEqual([['middleware/inbounds/3/turn-off-accounts']]);
  expect(loads(get, 'inbounds')).toBe(before + 1);
});

test('only an inbound that may still work offers to turn it off on the server', async () => {
  await openPage([inbound]);
  expect(await menu(3)).toEqual(['Links', 'Edit', 'Delete clients', 'Delete']);
});

test('a question stays open while its request runs, and a yes does not last', async () => {
  const { delete: remove } = await openPage([inbound]);
  const agree = 'I understand that the accounts stay on the server';
  let fail;
  const wait = () =>
    remove.mockReturnValueOnce(new Promise((_, reject) => (fail = () => reject(NOT_REMOVED))));
  wait();
  await action(3, 'Delete');
  await click('Delete');
  expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled();
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  await act(async () => fail());
  await userEvent.click(screen.getByRole('checkbox', { name: agree }));
  await click('Cancel');
  await gone();

  wait();
  await action(3, 'Delete');
  expect(screen.queryByRole('checkbox', { name: agree })).not.toBeInTheDocument();
  await click('Delete');
  await act(async () => fail());
  expect(screen.getByRole('checkbox', { name: agree })).not.toBeChecked();
  expect(screen.getByRole('button', { name: 'Remove from Elora only' })).toBeDisabled();
});

test('a busy server is told in its own words, and the question stays', async () => {
  const { delete: remove } = await openPage([inbound]);
  remove.mockRejectedValue(refused('busy', 'This host is busy. Try again.'));
  await action(3, 'Delete');
  await click('Delete', await dialog());

  await waitFor(() =>
    expect(Notification.danger).toHaveBeenCalledWith('This host is busy. Try again.')
  );
  expect(screen.queryByRole('button', { name: 'Remove from Elora only' })).not.toBeInTheDocument();
});

test.each([
  [
    'inbound',
    () => openPage([inbound]),
    3,
    'Delete "Main"? Its link is deleted too, and customers no longer get it. Elora\'s accounts on it are deleted on the server. This can\'t be undone.',
    'inbounds/3'
  ],
  [
    'host',
    () => openHosts(host),
    1,
    'Delete "Germany"? Its inbounds and their links are deleted too. Elora\'s accounts on them are deleted on the server. This can\'t be undone.',
    'hosts/1'
  ]
])(
  'deleting a %s that the server cannot clean offers to remove it from Elora only',
  async (_, open, id, text, url) => {
    const { delete: remove } = await open();
    remove.mockRejectedValueOnce(refused('accounts_not_removed', 'The server was not reached.'));
    await action(id, 'Delete');
    let question = await dialog();
    expect(question.getByText(text)).toBeInTheDocument();
    await click('Delete', question);

    expect(await screen.findByText('The server was not reached.')).toBeInTheDocument();
    expect(
      screen.getByText(
        'You can remove it from Elora only. Its accounts then stay on the server and may still work there.'
      )
    ).toBeInTheDocument();
    // asking again starts from the normal question
    await click('Cancel');
    await gone();
    remove.mockRejectedValueOnce(refused('accounts_not_removed', 'The server was not reached.'));
    await action(id, 'Delete');
    question = await dialog();
    await click('Delete', question);
    // the second click of a double click
    fireEvent.click(await screen.findByRole('button', { name: 'Remove from Elora only' }));
    expect(screen.getByRole('button', { name: 'Remove from Elora only' })).toBeDisabled();
    await userEvent.click(
      screen.getByRole('checkbox', { name: 'I understand that the accounts stay on the server' })
    );
    await click('Remove from Elora only');

    await gone();
    expect(remove.mock.calls).toEqual([[url], [url], [url, { params: { elora_only: true } }]]);
  }
);

test('Stop trying says that accounts may still work, also for a host that is on', async () => {
  const { post } = await openHosts({ ...host, accounts_off: 'pending' });
  expect(await menu(1)).toContain('Stop trying');
  await action(1, 'Stop trying');
  const question = await dialog();
  expect(
    question.getByText(
      'Stop trying to turn off accounts on "Germany"? Its accounts may still work on the server.'
    )
  ).toBeInTheDocument();
  await click('Stop trying', question);

  await gone();
  expect(post.mock.calls).toEqual([['middleware/hosts/1/stop-turning-off']]);
});

test('a host that may still work is turned off on the server', async () => {
  const { post } = await openHosts({ ...off, accounts_off: 'unknown' });
  expect(screen.getByText(MAY_WORK)).toBeInTheDocument();
  expect(await menu(1)).not.toContain('Stop trying');
  await action(1, 'Turn off on the server');
  await click('Turn off', await dialog());

  await gone();
  expect(post.mock.calls).toEqual([['middleware/hosts/1/turn-off-accounts']]);
});

test('turning off in the form asks first, then sends one request', async () => {
  const { put } = await openPage([inbound]);
  put.mockResolvedValue({ data: { ...inbound, enable: false, accounts_off: 'pending' } });
  await action(3, 'Edit');
  await screen.findByText('Edit inbound');
  await userEvent.click(screen.getByRole('checkbox', { name: 'Accounts on' }));
  await click('Save');

  expect(
    await screen.findByText(
      'Turn off the accounts of "Main"? Customers no longer get its links, and its accounts are turned off on the server.'
    )
  ).toBeInTheDocument();
  expect(put).not.toHaveBeenCalled();
  await click('Turn off');

  expect(await screen.findByText('Turning off')).toBeInTheDocument();
  expect(put).toHaveBeenCalledTimes(1);
  expect(put.mock.calls[0][1]).toMatchObject({ enable: false });
});

test.each([
  ['ok', false],
  ['off', false],
  ['missing', true],
  ['other_type', true],
  ['not_read', true]
])('the x-ui id of an inbound that is %s: editable %s', async (x_ui_state, editable) => {
  const { put } = await openPage([{ ...inbound, x_ui_state }]);
  await action(3, 'Edit');
  await screen.findByText('Edit inbound');
  // the page's filter has a host select too
  expect(screen.getByRole('dialog').querySelector('[name="host_id"]')).toBeNull();
  expect(field('key') !== null).toBe(editable);
  if (editable) fill('key', '12');
  await click('Save');

  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0][1]).toMatchObject({ host_id: 1, key: editable ? '12' : 7 });
});

test('Add inbounds opens the Hosts page', async () => {
  serve([]);
  render(
    <MemoryRouter initialEntries={['/inbounds']}>
      <Routes>
        <Route path="/inbounds" element={<Inbounds />} />
        <Route path="/hosts" element={<p>The hosts</p>} />
      </Routes>
    </MemoryRouter>
  );
  await click('Add inbounds');
  expect(screen.getByText('The hosts')).toBeInTheDocument();
});

test.each([
  ['a delete that worked', (done) => done.resolve({ data: {} }), 0],
  [
    'accounts that were not removed',
    (done) => done.reject(refused('accounts_not_removed', 'The server was not reached.')),
    1
  ]
])('leaving the page before the answer to %s', async (_, answer, messages) => {
  const done = {};
  const { delete: remove } = serve([inbound]);
  remove.mockImplementation(
    () => new Promise((resolve, reject) => Object.assign(done, { resolve, reject }))
  );
  const page = render(
    <MemoryRouter>
      <Inbounds />
    </MemoryRouter>
  );
  await screen.findByText('Main');
  await action(3, 'Delete');
  await click('Delete', await dialog());
  page.unmount();
  await act(async () => answer(done));
  expect(Notification.danger).toHaveBeenCalledTimes(messages);
  if (messages) expect(Notification.danger).toHaveBeenCalledWith('The server was not reached.');
});

test('a late answer of one form does not close the form of another inbound', async () => {
  const { put } = await openPage([inbound, { ...inbound, id: 4, key: 8, remark: 'Second' }]);
  let finish;
  put.mockReturnValue(new Promise((resolve) => (finish = resolve)));
  await action(3, 'Edit');
  fill('remark', 'First');
  await click('Save');
  await waitFor(() => expect(put).toHaveBeenCalled());
  await click('Cancel');
  await gone();
  await action(4, 'Edit');
  fill('remark', 'Typed');
  await act(async () => finish({ data: { ...inbound, remark: 'First' } }));

  expect(field('remark')).toHaveValue('Typed');
  expect(screen.getByRole('dialog')).toBeInTheDocument();
});
