import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import { following, inbound, link, linkDefaults, second, texts } from '../testing/data';
import { choose, click, field, fill, openLinks, openPage, reachable } from '../testing/page';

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
  // empty fields say what x-ui has now
  expect(field('remark')).toHaveAttribute('placeholder', 'From x-ui: Main');
  expect(field('port')).toHaveAttribute('placeholder', 'From x-ui: 8443');
  expect(field('host')).toHaveAttribute('placeholder', 'From x-ui: empty');
  expect(screen.getByText('From x-ui: tls')).toBeInTheDocument();
  expect(screen.getByText('From x-ui: h2, http/1.1')).toBeInTheDocument();
  for (const hidden of ['network', 'pbk', 'sid', 'spx'])
    expect(field(hidden)).not.toBeInTheDocument();
  fill('address', 'de.example.com');
  await click('Save');

  await waitFor(() => expect(server.post).toHaveBeenCalled());
  expect(server.post.mock.calls[0]).toEqual([
    'inbound-links',
    {
      remark: '',
      inbound_id: 3,
      port: '',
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
      network: null,
      finger_print: null,
      security: null,
      pinned: false
    }
  ]);
  expect(await within(dialog).findByText('New')).toBeInTheDocument();
  expect(screen.getByText('1 of 2 shown')).toBeInTheDocument();
});

const openForm = async (row, values) => {
  const server = await openPage([{ ...row, links: [{ ...following, ...values }] }]);
  server.put.mockResolvedValue({ data: following });
  const dialog = await openLinks();
  await click(`Edit ${values.remark || row.remark}`, within(dialog));
  await waitFor(() => expect(field('inbound_id')).toHaveValue('3'));
  return server;
};

test('only fields that the inbound uses are shown, and hidden values are kept', async () => {
  const defaults = { ...linkDefaults, security: 'none', network: 'grpc', uses_path: false };
  const row = { ...inbound, link_defaults: defaults };
  const { put } = await openForm(row, { sni: 'kept', path: '/kept', pbk: 'key', network: 'kcp' });
  for (const hidden of ['sni', 'finger_print', 'path', 'host', 'sid'])
    expect(field(hidden)).not.toBeInTheDocument();
  expect(field('pbk')).toHaveValue('key');
  expect(field('network')).toHaveValue('kcp');

  await choose('security', 'REALITY');
  expect(field('sni')).toHaveValue('kept');
  expect(screen.queryByText('From x-ui: h2, http/1.1')).not.toBeInTheDocument();
  await choose('network', 'ws');
  expect(field('path')).toHaveValue('/kept');
  await click('Save');
  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0][1]).toMatchObject({
    sni: 'kept',
    path: '/kept',
    security: 'reality',
    network: 'ws',
    finger_print: null
  });
});

test('a value goes back to x-ui when it is emptied', async () => {
  const { put } = await openForm(inbound, { port: 443, security: 'none', remark: 'Own' });
  fill('port', '');
  await choose('security', 'From x-ui: tls');
  await click('Save');
  await waitFor(() => expect(put).toHaveBeenCalled());
  expect(put.mock.calls[0][1]).toMatchObject({ port: '', security: null, remark: 'Own' });
});

test('an inbound that only its own server can reach, and a wrong port', async () => {
  const defaults = { ...linkDefaults, internal_only: true, address: null, port: null };
  const { put } = await openForm({ ...inbound, link_defaults: defaults }, {});
  expect(screen.getByText(/^This inbound listens only on its own server/)).toBeInTheDocument();
  fill('port', '70000');
  await click('Save');
  expect(await screen.findByText(/^Port must be a whole number/)).toBeInTheDocument();
  expect(put).not.toHaveBeenCalled();
});

test('before the first reading every field is shown', async () => {
  await openForm({ ...inbound, link_defaults: null }, {});
  expect(field('path')).toHaveAttribute('placeholder', 'From x-ui (not read yet)');
  expect(field('sni')).toBeInTheDocument();
});

const linkFields = {
  pinned: true,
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

test('a refused link stays in the form', async () => {
  const { put } = await openPage([inbound]);
  const error = { response: { status: 422 } };
  put.mockRejectedValue(error);
  const dialog = await openLinks();
  await click('Edit Fast', within(dialog));
  await waitFor(() => expect(field('inbound_id')).toHaveValue('3'));
  fill('remark', 'Typed');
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
  fill('remark', 'New');
  fill('port', '443');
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
