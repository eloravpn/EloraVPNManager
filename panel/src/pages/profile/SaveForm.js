import { useDispatch } from 'react-redux';
import { Stack } from '@mui/material';
import { Form, Formik } from 'formik';
import Button from 'components/button';
import Http from 'components/httpService/Http';
import Notification from 'components/toast';
import useMe from 'hooks/useMe';
import { saveMe } from 'store/action/me';

/** Saves only the fields named here, so one tab never overwrites another. */
const SaveForm = ({ fields, validationSchema, children }) => {
  const me = useMe();
  const dispatch = useDispatch();

  const save = (values) =>
    dispatch(saveMe(values))
      .then(() => Notification.success('Saved'))
      .catch((err) => Http.error(err));

  return (
    <Formik
      enableReinitialize
      initialValues={Object.fromEntries(fields.map((name) => [name, me[name] ?? '']))}
      validationSchema={validationSchema}
      onSubmit={save}
    >
      {({ isSubmitting }) => (
        <Form noValidate>
          <Stack spacing={3}>
            {children}
            <Button type="submit" isLoading={isSubmitting} sx={{ alignSelf: 'flex-end' }}>
              Save
            </Button>
          </Stack>
        </Form>
      )}
    </Formik>
  );
};

export default SaveForm;
