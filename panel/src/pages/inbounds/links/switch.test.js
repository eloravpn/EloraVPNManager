import { render, screen, waitFor, within } from '@testing-library/react';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import Hosts from 'pages/hosts';
import { following, inbound, link } from '../testing/data';
import { action, click, openLinks, openPage, serve } from '../testing/page';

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

const good = {
  id: 11,
  name: 'Fast',
  inbound: 'Main',
  old: 'vless://old',
  new: 'vless://new',
  problem: null,
  kept: { sni: 'own.example.com', alpns: ['h2', 'h3'] }
};
const bad = { ...good, id: 12, name: 'Old', new: null, problem: 'Not read yet.', kept: {} };

/** `answers`: the links of each reading, one after the other. */
const preview = (server, ...answers) => {
  const { get } = server;
  const asked = [];
  server.get = jest.fn((url, options) => {
    if (url !== 'inbound-links/switch') return get(url, options);
    asked.push(options.params);
    return Promise.resolve({ data: { links: answers.shift() } });
  });
  return asked;
};

test('one link: the old and the new text, then the list shows the new one', async () => {
  const server = await openPage([inbound]);
  const asked = preview(server, [good]);
  const dialog = await openLinks();
  await click('Switch Fast to x-ui', within(dialog));

  expect(await screen.findByText('vless://old')).toBeInTheDocument();
  expect(screen.getByText('vless://new')).toBeInTheDocument();
  expect(screen.getByText(/SNI own.example.com · ALPN h2,h3$/)).toBeInTheDocument();
  expect(asked).toEqual([{ link_id: 11 }]);

  server.post.mockImplementation(async () => {
    server.inbounds = [{ ...inbound, links: [{ ...following, id: 11 }] }];
    return { data: { switched: 1 } };
  });
  await click('Switch 1 link');
  expect(await within(dialog).findByText(following.preview)).toBeInTheDocument();
  expect(server.post).toHaveBeenCalledWith('inbound-links/switch', {
    links: [{ id: 11, new: 'vless://new' }]
  });
  expect(Notification.success).toHaveBeenCalledWith('Switched 1 link');
  expect(within(dialog).queryByText(link.preview)).not.toBeInTheDocument();
});

test('a whole host: links with a problem stay, and a change loads the list again', async () => {
  const server = serve([]);
  const asked = preview(
    server,
    [good, bad, { ...good, id: 13 }],
    [{ ...good, new: 'vless://newer' }]
  );
  render(<Hosts />);
  await screen.findByText('Germany');
  await action(1, 'Switch links to x-ui');
  expect(await screen.findByText('Stays as it is. Not read yet.')).toBeInTheDocument();
  expect(asked).toEqual([{ host_id: 1 }]);

  const error = { response: { status: 409, data: { detail: 'Something changed.' } } };
  server.post.mockRejectedValueOnce(error);
  await click('Switch 2 links');
  expect(await screen.findByText('vless://newer')).toBeInTheDocument();
  expect(Http.error).toHaveBeenCalledWith(error);
  expect(server.post.mock.calls[0][1].links.map(({ id }) => id)).toEqual([11, 13]);

  server.post.mockResolvedValue({ data: { switched: 1 } });
  await click('Switch 1 link');
  await waitFor(() => expect(Notification.success).toHaveBeenCalledWith('Switched 1 link'));
  expect(server.post.mock.calls[1][1].links).toEqual([{ id: 11, new: 'vless://newer' }]);
});

test('nothing to switch', async () => {
  const server = serve([]);
  preview(server, []);
  render(<Hosts />);
  await screen.findByText('Germany');
  await action(1, 'Switch links to x-ui');
  expect(await screen.findByText('Every link follows x-ui already.')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /^Switch \d/ })).not.toBeInTheDocument();
});
