import {
  summary,
  resultsLine,
  confirmText,
  notSending,
  messageLength,
  messageProblems,
  settingsProblems,
  percent
} from './autoMessageFormat';

describe('summary', () => {
  test('one sentence per kind, singular and plural', () => {
    expect(summary({ kind: 'renew_early', days: 3 })).toBe(
      'Sent 3 days before a service ends, unless it is already renewed.'
    );
    expect(summary({ kind: 'renew_early', days: 1 })).toContain('Sent 1 day before');
    expect(summary({ kind: 'test_to_paid', days: 0 })).toBe(
      'Sent when a free test ends, if they never bought.'
    );
    expect(summary({ kind: 'test_to_paid', days: 1 })).toContain('Sent 1 day after a free test');
    expect(summary({ kind: 'win_back', days: 30, repeat_days: 90 })).toContain(
      'Repeats every 90 days, at most 3 times.'
    );
  });
});

describe('results', () => {
  test('0 sent shows 0, not NaN', () => {
    expect(percent(0, 0)).toBe('0');
    expect(resultsLine({ sent: 0, used: 0, sales: 0, cost: 0 })).toBe(
      '0 sent · 0 used (0) · 0 sales · 0 cost'
    );
  });
  test('groups amounts and gives a percentage', () => {
    expect(resultsLine({ sent: 84, used: 31, sales: 12400000, cost: 1400000 })).toBe(
      '84 sent · 31 used (37%) · 12,400,000 Toman sales · 1,400,000 Toman cost'
    );
  });
});

describe('confirmText', () => {
  test('singular and plural', () => {
    expect(confirmText(1, 100, false)).toBe('1 customer matches now. Up to 100 are sent per day.');
    expect(confirmText(312, 100, false)).toBe(
      '312 customers match now. Up to 100 are sent per day, so the rest follow on the next days.'
    );
  });
  test('limit above the count, and the offer rules note', () => {
    expect(confirmText(5, 100, true)).toBe(
      "5 customers match now. Up to 100 are sent per day. The count does not apply the offer's own rules, so fewer may receive it."
    );
  });
});

describe('notSending', () => {
  test('only when on and blocked', () => {
    expect(notSending({ enabled: true, blocked_reason: 'The discount offer has ended.' })).toBe(
      'On, but not sending: The discount offer has ended.'
    );
    expect(notSending({ enabled: false, blocked_reason: 'x' })).toBeNull();
    expect(notSending({ enabled: true, blocked_reason: null })).toBeNull();
  });
});

describe('message checks', () => {
  test('placeholders per kind', () => {
    expect(messageProblems('renew_early', '{service_name} {days_left} {discount_code}')).toEqual(
      []
    );
    expect(messageProblems('win_back', 'hi')).toEqual(['The message must contain {discount_code}']);
    expect(messageProblems('win_back', '{service_name} {discount_code}')).toEqual([
      '{service_name} can only be used in the renewal reminder'
    ]);
    expect(messageProblems('test_to_paid', '{days_left} {discount_code}')).toHaveLength(1);
  });
  test('length counts the longest value of every placeholder', () => {
    expect(messageLength('{discount_code}').visible).toBe(15 + 32);
    expect(messageLength('{first_name}').visible).toBe(12 + 64);
    expect(messageProblems('win_back', `{discount_code}${'a'.repeat(4081)}`)).toEqual([
      'The message is longer than 4096 characters'
    ]);
    expect(messageProblems('win_back', `{discount_code}${'a'.repeat(4000)}`)).toEqual([]);
  });
  test('tags are not counted as visible text', () => {
    expect(messageLength('<b>x</b>{discount_code}').visible).toBe(1 + 15 + 32);
  });
});

describe('settingsProblems', () => {
  const ok = { days: 3, repeat_days: 90, daily_limit: 100 };
  test('edges', () => {
    expect(settingsProblems('renew_early', ok)).toEqual([]);
    expect(settingsProblems('renew_early', { ...ok, days: 2 })).toHaveLength(1);
    expect(settingsProblems('renew_early', { ...ok, days: 15 })).toHaveLength(1);
    expect(settingsProblems('test_to_paid', { ...ok, days: 0 })).toEqual([]);
    expect(settingsProblems('win_back', { ...ok, days: 7, repeat_days: 30 })).toEqual([]);
    expect(settingsProblems('win_back', { ...ok, days: 366 })).toHaveLength(1);
    expect(settingsProblems('win_back', { ...ok, days: 30, repeat_days: 29 })).toHaveLength(1);
    expect(settingsProblems('renew_early', { ...ok, daily_limit: 0 })).toHaveLength(1);
    expect(settingsProblems('renew_early', { ...ok, daily_limit: 1001 })).toHaveLength(1);
    expect(settingsProblems('renew_early', { ...ok, days: NaN })).toHaveLength(1);
  });
});
