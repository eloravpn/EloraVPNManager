import { createRef } from 'react';
import { act, render } from '@testing-library/react';
import InfoTransaction from '.';

jest.mock('hooks/useUsers', () => ({
  __esModule: true,
  default: () => ({ getUser: () => {}, user: null, isLoading: false })
}));
jest.mock('pages/components/user_info', () => ({
  __esModule: true,
  default: ({ children }) => children
}));

describe('transaction Info', () => {
  test('a customer name in the description cannot run script', () => {
    const ref = createRef();
    render(
      <InfoTransaction
        refrence={ref}
        pageName="Transaction"
        initial={{
          user: {},
          amount: 5000,
          // what escape_markdown left of a first name written with backslashes
          description: '<img src=x onerror=alert(1)\\> paid <code>7</code>\nthanks'
        }}
      />
    );
    act(() => ref.current.open());

    // the dialog is a portal, so look in the whole document
    expect(document.querySelector('img')).toBeNull();
    expect(document.querySelector('code').textContent).toBe('7');
    expect(document.body.textContent).toContain('<img');
    expect(document.querySelector('br')).not.toBeNull();
  });
});
