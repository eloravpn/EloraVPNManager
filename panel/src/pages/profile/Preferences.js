import { Autocomplete, FormHelperText, FormLabel, Stack, TextField } from '@mui/material';
import { useField } from 'formik';
import CheckBox from 'components/formik/checkbox';
import Radio from 'components/formik/radio';
import Select from 'components/formik/select';
import useMe from 'hooks/useMe';
import { visiblePages } from 'layout/MenuConfig';
import { timeZones } from 'utils/timeZones';
import SaveForm from './SaveForm';

const FIELDS = [
  'time_zone',
  'date_format',
  'language',
  'start_page',
  'rows_per_page',
  'alert_receipts',
  'alert_messages',
  'alert_system'
];

const DATE_FORMATS = [
  { id: 'gregorian', name: 'Gregorian' },
  { id: 'jalali', name: 'Jalali' }
];
const LANGUAGES = [
  { id: 'fa', name: 'فارسی' },
  { id: 'en', name: 'English' }
];
const ROWS = [10, 20, 30].map((id) => ({ id, name: String(id) }));

const TimeZone = () => {
  const [{ value }, , { setValue }] = useField('time_zone');
  return (
    <div>
      <Autocomplete
        id="time_zone"
        options={timeZones(value)}
        value={value}
        onChange={(event, zone) => setValue(zone)}
        disableClearable
        renderInput={(params) => <TextField {...params} label="Time zone" />}
      />
      <FormHelperText>
        For the times you see. Reports and day filters stay on Tehran days for everyone.
      </FormHelperText>
    </div>
  );
};

const Preferences = () => {
  const { role } = useMe();
  const pages = visiblePages(role).map(({ page, title }) => ({ id: page, name: title }));

  return (
    <SaveForm fields={FIELDS}>
      <TimeZone />
      <Radio name="date_format" label="Dates" options={DATE_FORMATS} row />
      <Radio name="language" label="Help language" options={LANGUAGES} row />
      <Select name="start_page" label="First page" options={pages} />
      <Select name="rows_per_page" label="Rows per table" options={ROWS} />
      <Stack component="fieldset" sx={{ border: 0, p: 0, m: 0 }}>
        <FormLabel component="legend">Bot alerts</FormLabel>
        <CheckBox name="alert_receipts" label="Payment receipts" />
        <CheckBox name="alert_messages" label="Customer messages" />
        <CheckBox name="alert_system" label="System problems" />
      </Stack>
    </SaveForm>
  );
};

export default Preferences;
