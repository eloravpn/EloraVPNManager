import { SEGMENTS, segmentLabel, deliveryEstimate, limitFor, errorDetail } from './campaignFormat';

describe('errorDetail', () => {
  const response = (detail) => ({ response: { data: { detail } } });

  test('always gives a string, whatever the server sends', () => {
    expect(errorDetail(response('Bot blocked'), 'Failed')).toBe('Bot blocked');
    expect(errorDetail(response([{ msg: 'a' }, { msg: 'b' }]), 'Failed')).toBe('a. b');
    expect(errorDetail(response({ odd: 1 }), 'Failed')).toBe('Failed');
    expect(errorDetail(new Error('offline'), 'Failed')).toBe('Failed');
  });
});

describe('campaignFormat', () => {
  test('lists the seven segments, with days only where needed', () => {
    expect(SEGMENTS).toHaveLength(7);
    const withDays = SEGMENTS.filter((s) => s.needsDays).map((s) => s.id);
    expect(withDays.sort()).toEqual(['expired_recently', 'expiring_soon', 'lapsed_buyers']);
  });

  test('segmentLabel fills in the number of days', () => {
    expect(segmentLabel('expired_recently', 30)).toBe('Expired in the last 30 days');
  });

  test('deliveryEstimate at 60 per minute', () => {
    expect(deliveryEstimate(5100)).toBe('about 1 h 25 min');
    expect(deliveryEstimate(720)).toBe('about 12 min');
    expect(deliveryEstimate(30)).toBe('under a minute');
  });

  test('limitFor applies the photo caption limit and 64 units per placeholder', () => {
    expect(limitFor({})).toBe(4096);
    expect(limitFor({ hasPhoto: true })).toBe(1024);
    expect(limitFor({ placeholders: 1 })).toBe(4032);
    expect(limitFor({ placeholders: 10 })).toBe(3456);
    expect(limitFor({ hasPhoto: true, placeholders: 2 })).toBe(896);
    expect(limitFor({ codes: 1 })).toBe(4064);
    expect(limitFor({ placeholders: 1, codes: 2 })).toBe(3968);
  });
});
