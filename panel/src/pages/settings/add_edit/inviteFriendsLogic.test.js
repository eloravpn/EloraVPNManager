import { validateLevels, renderInvitePreview } from './inviteFriendsLogic';

describe('validateLevels', () => {
  test('rejects an empty list', () => {
    expect(validateLevels([])).toEqual(expect.any(String));
  });

  test('rejects a first level that does not start at 0', () => {
    expect(validateLevels([{ from_count: 1, points: 5 }])).toEqual(expect.any(String));
  });

  test('rejects counts that are not strictly ascending', () => {
    expect(
      validateLevels([
        { from_count: 0, points: 5 },
        { from_count: 10, points: 9 },
        { from_count: 5, points: 12 }
      ])
    ).toEqual(expect.any(String));
    expect(
      validateLevels([
        { from_count: 0, points: 5 },
        { from_count: 0, points: 9 }
      ])
    ).toEqual(expect.any(String));
  });

  test('rejects negative points', () => {
    expect(validateLevels([{ from_count: 0, points: -1 }])).toEqual(expect.any(String));
  });

  test('rejects non-integer points', () => {
    expect(validateLevels([{ from_count: 0, points: 2.5 }])).toEqual(expect.any(String));
  });

  test('rejects points above 10000', () => {
    expect(validateLevels([{ from_count: 0, points: 10001 }])).toEqual(expect.any(String));
  });

  test('accepts points of exactly 10000', () => {
    expect(validateLevels([{ from_count: 0, points: 10000 }])).toBeNull();
  });

  test('rejects a non-integer from_count', () => {
    expect(validateLevels([{ from_count: '', points: 5 }])).toEqual(expect.any(String));
  });

  test('accepts the default levels', () => {
    expect(
      validateLevels([
        { from_count: 0, points: 5 },
        { from_count: 31, points: 15 },
        { from_count: 81, points: 25 }
      ])
    ).toBeNull();
  });
});

describe('renderInvitePreview', () => {
  test('replaces both macros', () => {
    expect(
      renderInvitePreview('سلام {first_name} {invite_link}', { firstName: 'Ali', link: 'L' })
    ).toBe('سلام Ali L');
  });

  test('replaces every occurrence of each macro', () => {
    expect(
      renderInvitePreview('{first_name} {invite_link} {first_name} {invite_link}', {
        firstName: 'Ali',
        link: 'L'
      })
    ).toBe('Ali L Ali L');
  });

  test('does not re-expand macros that appear inside a substituted value', () => {
    expect(
      renderInvitePreview('{first_name}|{invite_link}', { firstName: '{invite_link}', link: 'L' })
    ).toBe('{invite_link}|L');
  });
});
