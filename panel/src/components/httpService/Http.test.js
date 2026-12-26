import Http from './Http';
import Notification from '../toast';

jest.mock('../toast', () => ({ __esModule: true, default: { danger: jest.fn() } }));

test.each([
  ['a text', 'This zone still has hosts', 'This zone still has hosts'],
  ['a code with a text', { code: 'busy', message: 'Try again.' }, 'Try again.'],
  ['nothing', undefined, 'Conflict']
])('a refusal with %s shows a text', (_, detail, shown) => {
  Http.error({ response: { status: 409, data: { detail } } });
  expect(Notification.danger).toHaveBeenLastCalledWith(shown);
});
