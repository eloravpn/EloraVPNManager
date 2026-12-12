import { sampleShareUrl } from './inviteFormat';

describe('sampleShareUrl', () => {
  test('builds a Telegram share URL with encoded link and text', () => {
    const link = 'https://t.me/elora_bot?start=123';
    expect(sampleShareUrl(link, 'سلام')).toBe(
      `https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent('سلام')}`
    );
  });

  test('encodes & and # in the share text so they do not split the query', () => {
    const url = sampleShareUrl('https://t.me/b?start=1', 'سلام & #vpn');
    expect(url.split('&')).toHaveLength(2);
    expect(url).not.toContain('#');
    const text = new URL(url).searchParams.get('text');
    expect(text).toBe('سلام & #vpn');
  });

  test('round-trips the link through the url parameter', () => {
    const link = 'https://t.me/b?start=7';
    const url = sampleShareUrl(link, 'hi');
    expect(new URL(url).searchParams.get('url')).toBe(link);
  });
});
