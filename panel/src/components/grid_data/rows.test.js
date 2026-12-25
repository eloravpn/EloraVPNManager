import { render, screen, waitFor } from '@testing-library/react';
import HttpService from 'components/httpService';
import { MemoryRouter } from 'react-router-dom';
import { setPreferences } from 'utils/preferences';
import Desktop from './GridDesktop';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));

const rows = Array.from({ length: 25 }, (_, i) => ({ id: i + 1, note: `Note ${i + 1}` }));

const open = (props) => {
  const get = jest.fn().mockResolvedValue({ data: { notes: rows, total: rows.length } });
  HttpService.mockReturnValue({ get });
  render(
    <MemoryRouter>
      <Desktop
        url="notes"
        name="notes"
        columns={[{ field: 'note', headerName: 'Note' }]}
        defaultSort={{ value: 'created', ASC: false }}
        {...props}
      />
    </MemoryRouter>
  );
  return get;
};

afterEach(() => setPreferences(null));

test('a table asks the server for as many rows as the admin chose', async () => {
  setPreferences({ rows_per_page: 20 });
  const get = open({ paginateServ: true });
  await waitFor(() => expect(get).toHaveBeenCalled());
  expect(get.mock.calls[0][1].params).toMatchObject({ limit: 20, offset: 0 });
  expect(await screen.findByText('Note 1')).toBeInTheDocument();
});

test('a table that has every row shows as many as the admin chose', async () => {
  setPreferences({ rows_per_page: 20 });
  open();
  expect(await screen.findByText('Note 20')).toBeInTheDocument();
  expect(screen.queryByText('Note 21')).toBeNull();
});
