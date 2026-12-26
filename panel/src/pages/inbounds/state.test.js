import dayjs from 'dayjs';
import { hostContact, inboundState, linkState } from './state';
import { host, inbound, link } from './testing/data';

describe('x-ui state', () => {
  const failed = { ...host, last_error: 'x-ui did not answer.' };
  test.each([
    [
      'a host that is off',
      { host: { ...failed, enable: false }, x_ui_state: 'missing' },
      { text: 'Host is off', color: 'default', note: '' }
    ],
    [
      'missing',
      { host: failed, x_ui_state: 'missing', missing_since: '2026-12-24T10:00:00' },
      {
        text: 'Missing in x-ui',
        color: 'error',
        note: 'Not found since 1405/10/3 13:30. Accounts are not changed.'
      }
    ],
    [
      'another type',
      { host: failed, x_ui_state: 'other_type', other_protocol: 'trojan' },
      {
        text: 'Other type in x-ui',
        color: 'error',
        note: 'x-ui now has trojan under this ID. Accounts are not changed. If the inbound has another ID in x-ui now, edit the ID here. Removing it also deletes its links.'
      }
    ],
    [
      'a host that does not answer',
      { host: failed, x_ui_state: 'ok' },
      {
        text: 'Not reached',
        color: 'warning',
        note: 'Since 1405/10/3 13:30. x-ui did not answer.'
      }
    ],
    [
      'a host that never answered',
      { host: { ...failed, last_contact_at: null }, x_ui_state: 'not_read' },
      { text: 'Not reached', color: 'warning', note: 'x-ui did not answer.' }
    ],
    ['not read', { x_ui_state: 'not_read' }, { text: 'Not read yet', color: 'default', note: '' }],
    ['off', { x_ui_state: 'off' }, { text: 'Off in x-ui', color: 'warning', note: '' }],
    [
      'ok, with another type typed by hand',
      {},
      {
        text: 'OK',
        color: 'success',
        note: 'Entered as trojan, x-ui says vless.'
      }
    ],
    ['ok', { type: 'vless' }, { text: 'OK', color: 'success', note: '' }]
  ])('%s', (_, change, expected) => {
    expect(inboundState({ ...inbound, ...change })).toEqual(expected);
  });
});

test('last contact with a host', () => {
  const at = (minutes, last_error = null) =>
    hostContact({
      last_contact_at: dayjs().subtract(minutes, 'minute').toISOString().slice(0, -1),
      last_error
    }).text;
  expect(at(0)).toBe('Just now');
  // the clocks differ a little
  expect(at(-2)).toBe('Just now');
  expect(at(1)).toBe('1 min ago');
  expect(at(60)).toBe('1 h ago');
  expect(at(24 * 60)).toBe('1 day ago');
  expect(at(49 * 60)).toBe('2 days ago');

  expect(hostContact({ last_contact_at: null, last_error: null })).toEqual({
    text: 'Never',
    color: 'default',
    note: ''
  });
  expect(hostContact({ last_contact_at: null, last_error: 'Wrong password' })).toEqual({
    text: 'Never',
    color: 'warning',
    note: 'Wrong password'
  });
  expect(hostContact({ ...host, last_error: 'Wrong password' })).toEqual({
    text: 'Not reached since 1405/10/3 13:30',
    color: 'warning',
    note: 'Wrong password'
  });
});

test('a link is shown only when it, its inbound and its host are on', () => {
  const text = (change, row = inbound) => linkState({ ...link, ...change }, row).text;
  expect(text({})).toBe('Shown');
  expect(text({ develop: null })).toBe('Shown');
  expect(text({ develop: true })).toBe('Test only');
  expect(text({ enable: null })).toBe('Not shown: link is off');
  expect(text({}, { ...inbound, enable: false })).toBe('Not shown: accounts are off');
  expect(text({ problem: 'Broken' })).toBe('Not shown: has a problem');
  // also when it was off before it went missing
  const off = { ...inbound, x_ui_state: 'missing', off_in_x_ui: true };
  expect(text({}, off)).toBe('Shown');
  expect(text({ pinned: false }, off)).toBe('Not shown: off in x-ui');
  expect(text({ pinned: false })).toBe('Shown');
  expect(text({}, { ...inbound, host: { ...host, enable: false } })).toBe('Not shown: host is off');
});
