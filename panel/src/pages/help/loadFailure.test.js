import { render, screen } from '@testing-library/react';
import LazyHelp from './LazyHelp';

jest.mock('.', () => {
  throw new Error('chunk failed to download');
});

test('when the help code cannot be downloaded, the reader can reload', async () => {
  render(<LazyHelp audience="customers" />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Help could not be loaded');
  expect(screen.getByRole('button', { name: /Retry/ })).toBeInTheDocument();
});
