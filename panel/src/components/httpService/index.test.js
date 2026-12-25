import HttpService from './index';

// Jest cannot read the ES modules that axios offers first
jest.mock('axios', () => jest.requireActual('axios/dist/node/axios.cjs'));

const refuse = (url) =>
  HttpService()
    .post(url, null, {
      adapter: (config) => Promise.reject({ config, response: { status: 401 } })
    })
    .catch((error) => error.response.status);

beforeEach(() => {
  window.appConfig = { BASE_PREFIX: 'elora', BASE_URL: '/api' };
  // jsdom cannot reload and says so
  jest.spyOn(console, 'error').mockImplementation(() => {});
  localStorage.setItem('kept', 'yes');
});

afterEach(() => {
  jest.restoreAllMocks();
  localStorage.clear();
});

test('an ended session signs out', async () => {
  expect(await refuse('/users/')).toBe(401);
  expect(localStorage.getItem('kept')).toBeNull();
});

test('a wrong password at sign-in does not reload the page, which would hide the message', async () => {
  expect(await refuse('/admin/token')).toBe(401);
  expect(localStorage.getItem('kept')).toBe('yes');
});
