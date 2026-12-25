import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import HttpService from 'components/httpService';
import { createRef } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { menuItems, renderCell } from './cells';
import Desktop from './GridDesktop';
import Phone from './GridMobileV3';

jest.mock('components/httpService', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('components/httpService/Http', () => ({
  __esModule: true,
  default: { error: jest.fn() }
}));

beforeAll(() => {
  window.IntersectionObserver = class {
    observe() {}
    disconnect() {}
  };
});

const tabs = [
  { id: null, name: 'All' },
  { id: 'PENDING', name: 'Pending' }
];

describe.each([
  ['desktop', Desktop],
  ['phone', Phone]
])('%s list', (_, Grid) => {
  const setup = (get) => {
    HttpService.mockReturnValue({ get });
    const ref = createRef();
    render(
      <MemoryRouter>
        <Grid
          ref={ref}
          url="payments"
          name="payments"
          columns={[{ field: 'note', headerName: 'Note' }]}
          paginateServ
          propsFilter={{ user_id: '7' }}
          defaultSort={{ value: 'created', ASC: false }}
          tabsName="status"
          tabs={tabs}
        />
      </MemoryRouter>
    );
    return ref;
  };

  test('a failed load says so, and Retry loads the rows', async () => {
    const get = jest
      .fn()
      .mockRejectedValueOnce(new Error('down'))
      .mockResolvedValue({ data: { payments: [], total: 0 } });
    setup(get);
    expect(await screen.findByText('This list could not be loaded.')).toBeInTheDocument();
    expect(screen.queryByText('Nothing to show')).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() =>
      expect(screen.queryByText('This list could not be loaded.')).not.toBeInTheDocument()
    );
  });

  test('a drawer filter keeps the open tab and the customer of the link', async () => {
    const get = jest.fn().mockResolvedValue({ data: { payments: [], total: 0 } });
    const ref = setup(get);
    await userEvent.click(await screen.findByRole('tab', { name: 'Pending' }));
    act(() => ref.current.mergeFilters({ method: 'ONLINE' }));
    await waitFor(() =>
      expect(get.mock.calls[get.mock.calls.length - 1][1].params).toMatchObject({
        status: 'PENDING',
        method: 'ONLINE',
        user_id: '7'
      })
    );
  });
});

test('amounts leave the unit to the column heading', () => {
  const row = { total: 500000, total_discount_amount: 50000, amount: -1000 };
  render(
    <>
      {renderCell('total', row, 'total')}
      {renderCell('transactionStatus', row, 'amount')}
    </>
  );
  expect(screen.getByText('450,000')).toBeInTheDocument();
  expect(screen.getByText('-1,000')).toBeInTheDocument();
});

test('the menu hides what a row cannot do and keeps destructive actions last', () => {
  const actions = [
    { name: 'Delete', color: 'red' },
    { name: 'Edit' },
    { name: 'Refund', color: 'red', hidden: ({ row }) => !row.paid }
  ];
  expect(menuItems(actions, { row: { paid: false } }).map((i) => i.name)).toEqual([
    'Edit',
    'Delete'
  ]);
});

test('Refresh after scrolling on a phone loads the list from the start', async () => {
  let seen;
  window.IntersectionObserver = class {
    constructor(callback) {
      seen = () => callback([{ isIntersecting: true }]);
    }
    observe() {}
    disconnect() {}
  };
  const all = Array.from({ length: 31 }, (_, i) => ({ id: i + 1, note: `Note ${i + 1}` }));
  const get = jest.fn(async (url, { params: { offset, limit } }) => ({
    data: { payments: all.slice(offset, offset + limit), total: all.length }
  }));
  HttpService.mockReturnValue({ get });
  render(
    <Phone
      url="payments"
      name="payments"
      columns={[{ field: 'note', headerName: 'Note' }]}
      paginateServ
      defaultSort={{ value: 'created', ASC: false }}
    />
  );
  await screen.findByText('Note 30');
  act(() => seen());
  await screen.findByText('Note 31');

  await userEvent.click(screen.getByRole('button', { name: 'Refresh' }));
  expect(await screen.findByText('Note 1')).toBeInTheDocument();
  expect(get.mock.calls.pop()[1].params.offset).toBe(0);
});
