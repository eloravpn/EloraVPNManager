import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import { inbound, link, second, texts } from '../testing/data';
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
  fill('remark', 'New');
  fill('port', '443');
  fill('address', 'de.example.com');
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
