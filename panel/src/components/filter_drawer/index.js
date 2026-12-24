import { Stack } from '@mui/material';
import Button from 'components/button';
import CustomDrawer from 'components/drawer';
import { Form, Formik } from 'formik';
import { forwardRef } from 'react';

// Without onClear the button resets the form to its first values.
export const FilterButtons = ({ onClear }) => (
  <Stack direction="row" spacing={1}>
    <Button fullWidth type="submit">
      Apply filters
    </Button>
    <Button variant="text" color="inherit" type={onClear ? 'button' : 'reset'} onClick={onClear}>
      Clear
    </Button>
  </Stack>
);

const same = (values) => values;

/**
 * Filters of a list. They are merged into the grid's filters, so the open tab stays; for the
 * same reason a cleared field must be null, and a filter owned by the tabs must not be here.
 */
const FilterDrawer = forwardRef(
  ({ gridRef, initialValues, toParams = same, onApply, children }, ref) => {
    const apply = (values) => {
      gridRef.current.mergeFilters(toParams(values));
      onApply?.(values);
    };

    return (
      <Formik
        initialValues={initialValues}
        onSubmit={(values) => {
          apply(values);
          ref.current.onChange();
        }}
        onReset={() => apply(initialValues)}
      >
        <CustomDrawer ref={ref}>
          <Form>
            <Stack spacing={2} mb={2}>
              {children}
            </Stack>
            <FilterButtons />
          </Form>
        </CustomDrawer>
      </Formik>
    );
  }
);

export default FilterDrawer;
