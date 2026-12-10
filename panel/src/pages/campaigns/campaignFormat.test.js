import { SEGMENTS, segmentLabel, deliveryEstimate, limitFor } from './campaignFormat';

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

  test('limitFor applies the photo caption limit and the name headroom', () => {
    expect(limitFor({})).toBe(4096);
    expect(limitFor({ hasPhoto: true })).toBe(1024);
    expect(limitFor({ hasPlaceholder: true })).toBe(3896);
    expect(limitFor({ hasPhoto: true, hasPlaceholder: true })).toBe(824);
  });
});
