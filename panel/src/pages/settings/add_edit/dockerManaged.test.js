import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import Basic from './Basic';
import SSL from './SSL';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('components/httpService/Http', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() }
}));

const saved = {
  UVICORN_HOST: '0.0.0.0',
  UVICORN_PORT: '8080',
  UVICORN_SSL_CERTFILE: '/cert.pem',
  UVICORN_SSL_KEYFILE: '/key.pem',
  CUSTOM_BASE_URL: 'https://panel.example.com/api/',
  SUBSCRIPTION_BASE_URL: 'https://panel.example.com/api/sub',
  TELEGRAM_CHANNEL: 'example'
};

let post;
beforeEach(() => {
  post = jest.fn(() => Promise.resolve({}));
  HttpService.mockReturnValue({ post });
});

const save = async () => {
  await userEvent.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(post).toHaveBeenCalled());
  return post.mock.calls[0][1].settings;
};

test('in Docker, Basic hides address and port and saves only the two links', async () => {
  // a port the form would reject must not block Save when its field is hidden
  render(<Basic initial={{ ...saved, UVICORN_PORT: '443' }} managedByDocker />);
  expect(screen.queryByLabelText('Uvicorn host')).toBeNull();
  expect(screen.queryByLabelText('Uvicorn port')).toBeNull();
  expect(screen.getByText('Port and address are managed by Docker.')).toBeInTheDocument();
  expect(await save()).toEqual({
    CUSTOM_BASE_URL: saved.CUSTOM_BASE_URL,
    SUBSCRIPTION_BASE_URL: saved.SUBSCRIPTION_BASE_URL
  });
});

test('in Docker, SSL has nothing to save', () => {
  render(<SSL initial={saved} managedByDocker />);
  expect(screen.getByText('HTTPS certificates are managed by Docker.')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Save' })).toBeNull();
  expect(screen.queryByRole('textbox')).toBeNull();
});

test('outside Docker, Basic is unchanged', async () => {
  render(<Basic initial={saved} managedByDocker={false} />);
  expect(screen.getByLabelText('Uvicorn host')).toBeInTheDocument();
  expect(screen.getByLabelText('Uvicorn port')).toBeInTheDocument();
  expect(screen.queryByText(/managed by Docker/)).toBeNull();
  expect(await save()).toEqual(saved);
});

test('outside Docker, SSL is unchanged', async () => {
  render(<SSL initial={saved} managedByDocker={false} />);
  expect(screen.queryByText(/managed by Docker/)).toBeNull();
  expect(await save()).toEqual(saved);
});
