// Quick-filter segments; ids match UserSegment in src/users/service.py.
const SEGMENTS = [
  { id: 'all', name: 'All' },
  { id: 'active', name: 'Active customers' },
  { id: 'debt', name: 'In debt' },
  { id: 'balance', name: 'Has balance' },
  { id: 'referrers', name: 'Referrers' },
  { id: 'no_accounts', name: 'No accounts' },
  { id: 'new', name: 'New (7 days)' },
  { id: 'disabled', name: 'Disabled / banned' }
];

export default SEGMENTS;
