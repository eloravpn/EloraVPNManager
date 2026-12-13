import {
  validateLevels,
  renderInvitePreview,
  shareTextFits,
  inviteMessageFits,
  shareTextPlacementError,
  renderSharePreview
} from './inviteFriendsLogic';

// The same limits the server applies, see src/referral/settings.py.
describe('length limits', () => {
  test('share text must fit in the share button link', () => {
    expect(shareTextFits('س'.repeat(322))).toBe(true);
    expect(shareTextFits('س'.repeat(323))).toBe(false);
    // Python's quote encodes these, encodeURIComponent does not
    expect(shareTextFits('!'.repeat(644))).toBe(true);
    expect(shareTextFits('!'.repeat(645))).toBe(false);
  });

  test('share text with the macro is measured without the text parameter', () => {
    expect(shareTextFits(`{invite_link} ${'a'.repeat(1935)}`)).toBe(true);
    expect(shareTextFits(`{invite_link} ${'a'.repeat(1936)}`)).toBe(false);
  });

  test('invite message is measured with the longest link and name', () => {
    expect(inviteMessageFits(`{invite_link}${'a'.repeat(4032)}`)).toBe(true);
    expect(inviteMessageFits(`{invite_link}${'a'.repeat(4033)}`)).toBe(false);
    expect(inviteMessageFits(`{first_name}{invite_link}${'a'.repeat(3840)}`)).toBe(true);
    expect(inviteMessageFits(`{first_name}{invite_link}${'a'.repeat(3900)}`)).toBe(false);
  });
});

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

  test('rejects points above 1000000', () => {
    expect(validateLevels([{ from_count: 0, points: 1000001 }])).toEqual(expect.any(String));
  });

  test('accepts points of exactly 1000000', () => {
    expect(validateLevels([{ from_count: 0, points: 1000000 }])).toBeNull();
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

describe('share text macro', () => {
  test('rejects broken macro placement', () => {
    [
      'join:{invite_link}now',
      'join{invite_link}',
      '{invite_link}/now',
      '{invite_link}?ref=x',
      '{invite_link}=1',
      '{invite_link}.now',
      '{invite_link}را',
      '  @elora {invite_link}'
    ].forEach((text) => expect(shareTextPlacementError(text)).toEqual(expect.any(String)));
    ['{invite_link}', 'join: {invite_link}.', '{invite_link}?', '@elora join'].forEach((text) =>
      expect(shareTextPlacementError(text)).toBeNull()
    );
  });

  test('share preview shows where the link lands', () => {
    expect(renderSharePreview('a {invite_link} b {invite_link}', 'L')).toBe('a L b L');
    expect(renderSharePreview('{invite-link} {first_name}', 'L')).toBe(
      'L\n{invite-link} {first_name}'
    );
  });
});
