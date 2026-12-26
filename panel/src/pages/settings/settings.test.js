import React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import Settings from './index';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));

const BASIC = {
  UVICORN_HOST: '0.0.0.0',
  UVICORN_PORT: '8080',
  CUSTOM_BASE_URL: 'https://example.com',
  SUBSCRIPTION_BASE_URL: 'https://example.com/api/sub'
};
const SSL = { UVICORN_SSL_CERTFILE: '/old.crt', UVICORN_SSL_KEYFILE: '/old.key' };

let post;

const openTab = (name) => userEvent.click(screen.getByText(name));

const change = (label, value) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

const save = async () => {
  const calls = post.mock.calls.length;
  await userEvent.click(screen.getByText('Save'));
  await waitFor(() => expect(post).toHaveBeenCalledTimes(calls + 1));
  // what the server receives: JSON drops undefined values
  return JSON.parse(JSON.stringify(post.mock.calls[calls][1])).settings;
};

beforeEach(async () => {
  const stored = { ...BASIC, ...SSL, TELEGRAM_CHANNEL: 'old_channel', NO_TAB_KEY: 'x' };
  post = jest.fn().mockResolvedValue({ data: {} });
  HttpService.mockReturnValue({
    get: jest.fn().mockResolvedValue({
      data: Object.entries(stored).map(([key, value]) => ({ key, value }))
    }),
    post
  });
  render(
    <MemoryRouter>
      <Settings />
    </MemoryRouter>
  );
  await screen.findByDisplayValue(BASIC.SUBSCRIPTION_BASE_URL);
});

test('each tab posts only its own keys, so it cannot overwrite another tab', async () => {
  await openTab('Telegram Bot');
  change('Telgeram Channel', 'new_channel');
  expect(await save()).toEqual({ TELEGRAM_CHANNEL: 'new_channel' });

  await openTab('Basic');
  expect(await save()).toEqual(BASIC);

  await openTab('SSL');
  expect(await save()).toEqual(SSL);
});

test.each([
  ['Telegram Bot', 'Telgeram Channel', 'new_channel', 'SSL'],
  ['Basic', 'Custom Base URL', 'https://new.example.com', 'SSL'],
  ['SSL', 'SSL Public Cert file path', '/new.crt', 'Basic']
])('%s shows the saved value after switching away and back', async (tab, label, value, other) => {
  await openTab(tab);
  change(label, value);
  await save();
  await openTab(other);
  await openTab(tab);
  expect(await screen.findByLabelText(label)).toHaveValue(value);
});

test('a failed save does not change what the tab shows as stored', async () => {
  post.mockRejectedValue({ response: { status: 500 } });
  await openTab('SSL');
  change('SSL Public Cert file path', '/new.crt');
  await save();
  await openTab('Basic');
  await openTab('SSL');
  expect(screen.getByLabelText('SSL Public Cert file path')).toHaveValue('/old.crt');
});
