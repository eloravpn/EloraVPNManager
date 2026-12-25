import { Alert, Box } from '@mui/material';
import Button from 'components/button';
import DatePicker from 'components/formik/date_picker';
import HttpService from 'components/httpService';
import Http from 'components/httpService/Http';
import Loading from 'components/loading';
import { Form, Formik } from 'formik';
import { useCallback, useEffect, useRef, useState } from 'react';
import { periodParams } from './periodUtils';

/** From and To, and under them what `url` answers for that period. */
const PeriodView = ({ url, initial, children }) => {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const requestRef = useRef(0);
  const initialRef = useRef(initial);

  const load = useCallback(
    (values) => {
      const request = ++requestRef.current;
      setData(null);
      setFailed(false);
      HttpService()
        .get(url, { params: periodParams(values) })
        .then((res) => request === requestRef.current && setData(res.data))
        .catch((err) => {
          if (request !== requestRef.current) return;
          Http.error(err);
          setFailed(true);
        });
    },
    [url]
  );

  useEffect(() => {
    load(initialRef.current);
  }, [load]);

  return (
    <>
      <Formik initialValues={initial} onSubmit={load}>
        <Form>
          <Box display="flex" flexWrap="wrap" gap={1} mb={2} maxWidth={560}>
            {[
              ['start_date', 'From'],
              ['end_date', 'To (included)']
            ].map(([name, label]) => (
              <Box key={name} flex="1 1 160px">
                <DatePicker
                  day
                  name={name}
                  label={label}
                  slotProps={{
                    textField: { size: 'small' },
                    actionBar: { actions: ['clear', 'cancel', 'accept'] }
                  }}
                />
              </Box>
            ))}
            <Button type="submit" sx={{ alignSelf: 'flex-start' }}>
              Show
            </Button>
          </Box>
        </Form>
      </Formik>
      {failed && <Alert severity="error">The figures could not be loaded. Try again.</Alert>}
      {!failed && !data && <Loading size={35} />}
      {data && children(data)}
    </>
  );
};

export default PeriodView;
