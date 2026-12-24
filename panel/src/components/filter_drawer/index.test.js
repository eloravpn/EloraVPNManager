import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import TextField from 'components/formik/textfield';
import { createRef } from 'react';
import FilterDrawer from '.';

test('filters are merged into the list, and Clear sends the empty values', async () => {
  const mergeFilters = jest.fn();
  const ref = createRef();
  render(
    <FilterDrawer
      ref={ref}
      gridRef={{ current: { mergeFilters } }}
      initialValues={{ order_id: '' }}
      toParams={(values) => ({ order_id: values.order_id || null })}
    >
      <TextField name="order_id" label="Order ID" />
    </FilterDrawer>
  );
  act(() => ref.current.onChange());
  await userEvent.type(screen.getByLabelText('Order ID'), '12');
  await userEvent.click(screen.getByRole('button', { name: 'Clear' }));
  expect(mergeFilters).toHaveBeenLastCalledWith({ order_id: null });
  expect(screen.getByLabelText('Order ID')).toHaveValue('');

  await userEvent.type(screen.getByLabelText('Order ID'), '12');
  await userEvent.click(screen.getByRole('button', { name: 'Apply filters' }));
  await waitFor(() => expect(mergeFilters).toHaveBeenLastCalledWith({ order_id: '12' }));
});
