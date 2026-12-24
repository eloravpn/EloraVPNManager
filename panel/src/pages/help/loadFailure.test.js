import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import AppRoutes from 'routes';

// ES modules, which this Jest cannot load; nothing here calls the API
jest.mock('axios', () => ({}));
jest.mock('pages/help', () => {
  throw new Error('chunk failed to download');
});

test('when the help code cannot be downloaded, the reader can reload', async () => {
  window.appConfig = { BASE_PREFIX: 'elora' };
  render(
    <MemoryRouter initialEntries={['/guide']}>
      <AppRoutes />
    </MemoryRouter>
  );
  expect(await screen.findByRole('alert')).toHaveTextContent('Help could not be loaded');
  expect(screen.getByRole('button', { name: /Retry/ })).toBeInTheDocument();
});
