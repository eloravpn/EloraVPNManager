import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import { following, inbound, link, second } from '../testing/data';
import { click, openLinks, openPage, reachable } from '../testing/page';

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

test('the links of an inbound, and their problems in words', async () => {
  await openPage([
    {
      ...inbound,
      links: [
        link,
        { ...link, id: 12, remark: 'Old', type: 'trojan', develop: true },
        {
          ...link,
          id: 13,
          remark: null,
          address: null,
          preview: null,
          problem: 'Reason',
          enable: false
        }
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
  expect(broken.getByText('Reason')).toBeInTheDocument();
  expect(broken.queryByRole('button', { name: /^Copy sample/ })).not.toBeInTheDocument();
});

test('a link that follows x-ui shows what customers get now', async () => {
  await openPage([
    {
      ...inbound,
      links: [
        following,
        { ...following, id: 22, remark: 'Own', address: 'own.example.com', port: 443 },
        { ...link, id: 23 }
      ]
    }
  ]);
  const dialog = await openLinks();
  const [blank, own, pinned] = within(dialog)
    .getAllByRole('listitem')
    .map((item) => within(item));

  expect(blank.getByText('Main')).toBeInTheDocument();
  expect(blank.getByText('x-ui.example.com:8443 · ws · tls')).toBeInTheDocument();
  expect(blank.queryByText(/as VLESS/)).not.toBeInTheDocument();
  expect(blank.queryByText('Fixed values')).not.toBeInTheDocument();
  expect(blank.queryByRole('button', { name: /^Switch/ })).not.toBeInTheDocument();
  expect(own.getByText('own.example.com:443 · ws · tls')).toBeInTheDocument();
  expect(pinned.getByText('Fixed values')).toBeInTheDocument();
  expect(pinned.getByRole('button', { name: 'Switch Fast to x-ui' })).toBeInTheDocument();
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
  await click('Delete');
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
  await click('Delete');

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

test('an inbound without a name says so', async () => {
  await openPage([second, { ...inbound, remark: null }]);
  const dialog = await openLinks();
  expect(within(dialog).getByRole('heading', { name: /Links: Germany \/ No Name/ })).toBeVisible();
  await click('New link', within(dialog));
  expect(await screen.findByText('Germany: No Name')).toBeInTheDocument();
});

// while a link is deleted, and while its inbound is read again
test.each(['delete', 'get'])(
  'leaving the page before an answer is not an error (%s)',
  async (step) => {
    let finish;
    const server = await openPage([inbound]);
    const dialog = await openLinks();
    await click('Delete Fast', within(dialog));
    await screen.findByText('Delete "Fast"? This can\'t be undone.');
    server[step].mockImplementation(() => new Promise((resolve) => (finish = resolve)));
    await click('Delete');
    await waitFor(() => expect(server[step]).toHaveBeenCalled());
    server.unmount();
    await act(async () => finish({ data: inbound }));
    expect(Http.error).not.toHaveBeenCalled();
    expect(Notification.danger).not.toHaveBeenCalled();
  }
);
