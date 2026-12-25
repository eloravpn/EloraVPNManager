import { LocalizationProvider } from '@mui/x-date-pickers';
import { AdapterDayjs } from '@mui/x-date-pickers/AdapterDayjs';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import dayjs from 'dayjs';
import { Form, Formik } from 'formik';
import { setPreferences } from 'utils/preferences';
import DatePicker from '.';

const open = (value, props) => {
  const onSubmit = jest.fn();
  render(
    <LocalizationProvider dateAdapter={AdapterDayjs}>
      <Formik initialValues={{ when: value }} onSubmit={onSubmit}>
        <Form>
          <DatePicker name="when" label="When" {...props} />
          <button type="submit">Save</button>
        </Form>
      </Formik>
    </LocalizationProvider>
  );
  return onSubmit;
};

const pick = async (day, onSubmit) => {
  await userEvent.click(screen.getByLabelText('When'));
  await userEvent.click(await screen.findByRole('gridcell', { name: day }));
  await userEvent.click(screen.getByRole('button', { name: 'OK' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  await userEvent.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(onSubmit).toHaveBeenCalled());
  return onSubmit.mock.calls[0][0].when;
};

afterEach(() => setPreferences(null));

test('a moment is shown and picked in the zone of the admin, at the same time of day', async () => {
  setPreferences({ time_zone: 'Europe/Berlin', date_format: 'gregorian' });
  // 00:30 on the 25th in Berlin
  const onSubmit = open('2026-12-24T23:30:00');
  expect(screen.getByLabelText('When')).toHaveValue('12/25/2026');
  expect((await pick('28', onSubmit)).toISOString()).toBe('2026-12-27T23:30:00.000Z');
});

test('a day filter holds the day itself', async () => {
  setPreferences({ time_zone: 'America/Los_Angeles', date_format: 'gregorian' });
  const onSubmit = open(dayjs('2026-12-24'), { day: true });
  expect(screen.getByLabelText('When')).toHaveValue('12/24/2026');
  expect(screen.getByText('Tehran days')).toBeInTheDocument();
  expect((await pick('28', onSubmit)).format('YYYY-MM-DD')).toBe('2026-12-28');
});
