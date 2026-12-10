import { render } from '@testing-library/react';
import View from './View';

jest.mock('hooks/useUsers', () => ({
  __esModule: true,
  default: () => ({ getUser: () => {}, user: null, isLoading: false })
}));
jest.mock('pages/components/user_info', () => ({
  __esModule: true,
  default: ({ children }) => children
}));

describe('notification View', () => {
  test('renders the stored message through the Telegram HTML sanitizer', () => {
    const { container } = render(
      <View initial={{ message: 'Hi <b>there</b><script>alert(1)</script>' }} />
    );

    expect(container.querySelector('script')).toBeNull();
    expect(container.querySelector('b').textContent).toBe('there');
  });
});
