import React from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Form, Formik } from 'formik';
import { getFullUser, lookupUsers } from 'services/usersService';
import UserSelect from './users';

jest.mock('services/usersService', () => ({
  getFullUser: jest.fn(),
  lookupUsers: jest.fn()
}));

const ROW = { id: 7, username: 'sara', first_name: 'Sara', balance: -100, enable: true };
const FULL = { ...ROW, accounts: [{ id: 1 }] };

const setup = (initial, props) => {
  const onSubmit = jest.fn();
  render(
    <Formik initialValues={{ user_id: initial }} onSubmit={onSubmit}>
      <Form>
        <UserSelect name="user_id" label="Customer" {...props} />
      </Form>
    </Formik>
  );
  return onSubmit;
};

beforeEach(() => {
  lookupUsers.mockReset().mockResolvedValue([ROW]);
  getFullUser.mockReset().mockResolvedValue(FULL);
});

test('fetches only when opened, and a keyboard pick returns the full user', async () => {
  const onChange = jest.fn();
  const onSubmit = setup(0, { onChange });
  expect(lookupUsers).not.toHaveBeenCalled();

  screen.getByRole('button', { name: 'Customer' }).focus();
  await userEvent.keyboard('{Enter}');
  const row = await screen.findByRole('button', { name: /Sara/ });
  expect(lookupUsers).toHaveBeenCalledWith(
    expect.objectContaining({ sort: '-modified', segment: 'all', offset: 0, limit: 30 })
  );

  row.focus();
  await userEvent.keyboard('{Enter}');
  await waitFor(() => expect(onChange).toHaveBeenCalledWith(FULL));
  expect(await screen.findByRole('button', { name: 'Customer: Sara' })).toBeInTheDocument();
  expect(onSubmit).not.toHaveBeenCalled();
});

test('shows the name of a value set from outside, and clears it', async () => {
  setup('7');
  expect(await screen.findByRole('button', { name: 'Customer: Sara' })).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Clear Customer' }));
  expect(screen.getByRole('button', { name: 'Customer' })).toBeInTheDocument();
});

test('search and filter reach the API, and a failure is not reported as "no users"', async () => {
  setup(null);
  await userEvent.click(screen.getByRole('button', { name: 'Customer' }));
  await screen.findByRole('button', { name: /Sara/ });

  lookupUsers.mockRejectedValue(new Error('down'));
  await userEvent.click(screen.getByRole('button', { name: 'In debt' }));
  await userEvent.type(screen.getByRole('searchbox', { name: 'Search users' }), '@sara');

  await waitFor(() =>
    expect(lookupUsers).toHaveBeenLastCalledWith(
      expect.objectContaining({ q: 'sara', segment: 'debt' })
    )
  );
  expect(await screen.findByText('Could not load users.')).toBeInTheDocument();
  expect(screen.queryByText(/No users found/)).not.toBeInTheDocument();
});

test('loads the next page after the rows already shown', async () => {
  const rows = Array.from({ length: 30 }, (_, i) => ({ ...ROW, id: i + 1, first_name: `U${i}` }));
  lookupUsers.mockResolvedValueOnce(rows);
  setup(null);
  await userEvent.click(screen.getByRole('button', { name: 'Customer' }));
  await userEvent.click(await screen.findByRole('button', { name: 'Load more' }));

  expect(lookupUsers).toHaveBeenLastCalledWith(expect.objectContaining({ offset: 30 }));
  expect(await screen.findByRole('button', { name: /Sara/ })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /U29/ })).toBeInTheDocument();
}, 30000); // role queries over 30 rows can pass Jest's default 5 s on a busy machine

test('a pick that arrives after the sheet was dismissed is ignored', async () => {
  let resolve;
  getFullUser.mockReturnValue(new Promise((done) => (resolve = done)));
  const onChange = jest.fn();
  setup(null, { onChange });
  await userEvent.click(screen.getByRole('button', { name: 'Customer' }));
  await userEvent.click(await screen.findByRole('button', { name: /Sara/ }));
  await userEvent.keyboard('{Escape}');
  await act(async () => resolve(FULL));

  expect(onChange).not.toHaveBeenCalled();
  await waitFor(() => expect(screen.queryByRole('searchbox')).not.toBeInTheDocument());
});
