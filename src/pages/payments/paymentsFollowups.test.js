import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Form, Formik } from 'formik';
import * as yup from 'yup';
import { LocalizationProvider } from '@mui/x-date-pickers';
import { AdapterDayjs } from '@mui/x-date-pickers/AdapterDayjs';
import Select from 'components/formik/select';
import DatePicker from 'components/formik/date_picker';
import UserSelect from 'pages/components/select/users';

jest.mock('hooks/useUsers', () => () => ({
  getUsers: jest.fn(),
  users: [],
  isLoading: false,
  setUsers: jest.fn()
}));

const VERIFY_OPTIONS = [
  { id: null, name: 'All' },
  { id: true, name: 'Verified' },
  { id: false, name: 'Unverified' }
];

describe('Payments E2E follow-up regressions', () => {
  test('Select displays "Unverified" when boolean false option is selected', async () => {
    render(
      <Formik initialValues={{ verify: null }} onSubmit={jest.fn()}>
        <Form>
          <Select name="verify" label="Verification" options={VERIFY_OPTIONS} />
        </Form>
      </Formik>
    );

    const combobox = screen.getByRole('combobox', { name: 'Verification' });
    await userEvent.click(combobox);
    await userEvent.click(screen.getByRole('option', { name: 'Unverified' }));

    expect(combobox).toHaveTextContent('Unverified');
  });

  test('DatePicker exposes accessible labels and is not marked invalid when empty or after reset', async () => {
    render(
      <LocalizationProvider dateAdapter={AdapterDayjs}>
        <Formik initialValues={{ start_date: null, end_date: null }} onSubmit={jest.fn()}>
          {({ resetForm, setFieldValue }) => (
            <Form>
              <DatePicker name="start_date" label="Paid From" />
              <DatePicker name="end_date" label="Paid To" />
              <button type="button" onClick={() => setFieldValue('start_date', '2026-12-06')}>
                Set Date
              </button>
              <button type="button" onClick={() => resetForm()}>
                Reset
              </button>
            </Form>
          )}
        </Formik>
      </LocalizationProvider>
    );

    const paidFrom = screen.getByLabelText('Paid From');
    const paidTo = screen.getByLabelText('Paid To');
    expect(paidFrom).toHaveAttribute('aria-invalid', 'false');
    expect(paidTo).toHaveAttribute('aria-invalid', 'false');

    await userEvent.click(screen.getByRole('button', { name: 'Set Date' }));
    await userEvent.click(screen.getByRole('button', { name: 'Reset' }));

    expect(paidFrom).toHaveValue('');
    expect(paidFrom).toHaveAttribute('aria-invalid', 'false');
    expect(paidTo).toHaveAttribute('aria-invalid', 'false');
  });

  test('UserSelect respects custom label and shows inline validation error on submit', async () => {
    const schema = yup.object({
      user_id: yup
        .number()
        .typeError('Please select a user')
        .moreThan(0, 'Please select a user')
        .required('Please select a user')
    });

    const { rerender } = render(
      <Formik initialValues={{ user_id: null }} onSubmit={jest.fn()}>
        <Form>
          <UserSelect name="user_id" label="Users" />
        </Form>
      </Formik>
    );

    expect(screen.getByText('Users')).toBeInTheDocument();

    rerender(
      <Formik initialValues={{ user_id: 0 }} validationSchema={schema} onSubmit={jest.fn()}>
        <Form>
          <UserSelect name="user_id" label="Select User" />
          <button type="submit">Submit</button>
        </Form>
      </Formik>
    );

    expect(screen.getByText('Select User')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Submit' }));

    await waitFor(() => {
      expect(screen.getByText('Please select a user')).toBeInTheDocument();
    });
  });
});
