import { createRef } from 'react';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Modal from '.';

test('opened again while it fades out, it starts with new content', async () => {
  const modal = createRef();
  render(
    <Modal ref={modal} title="Form">
      <input aria-label="Name" />
    </Modal>
  );
  act(() => modal.current.changeStatus());
  await userEvent.type(screen.getByLabelText('Name'), 'old');
  act(() => modal.current.close());
  act(() => modal.current.changeStatus());

  expect(screen.getByLabelText('Name')).toHaveValue('');
});
