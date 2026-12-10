import {
  sanitizeTelegramHtml,
  visibleLength,
  wrapSelection,
  isAllowedLink,
} from './telegramHtml';

describe('sanitizeTelegramHtml', () => {
  test('escapes script instead of running it', () => {
    const out = sanitizeTelegramHtml('<b>x</b><script>alert(1)</script>');
    expect(out).not.toContain('<script');
    expect(out).toContain('&lt;script&gt;');
    expect(out.startsWith('<b>x</b>')).toBe(true);
  });

  test('img is shown as text, never as an element', () => {
    const out = sanitizeTelegramHtml('<img src=x onerror=alert(1)>');
    expect(out).not.toContain('<img');
    expect(out).toContain('&lt;img');
  });

  test('javascript links are dropped and their href is not emitted', () => {
    const out = sanitizeTelegramHtml('<a href="javascript:alert(1)">x</a>');
    expect(out).not.toContain('href');
    expect(out).not.toContain('javascript');
    expect(out).toContain('x');
  });

  test('a literal < followed by a digit survives as text (Review Focus 5)', () => {
    expect(sanitizeTelegramHtml('<10GB')).toBe('&lt;10GB');
    expect(visibleLength('<10GB')).toBe(5);
  });

  test('keeps only allowed tags and strips every attribute', () => {
    expect(sanitizeTelegramHtml('<b onclick="x">a</b>')).toBe('<b>a</b>');
    expect(sanitizeTelegramHtml('<strong>a</strong><i>b</i><u>c</u>')).toBe(
      '<strong>a</strong><i>b</i><u>c</u>'
    );
    expect(sanitizeTelegramHtml('<code>a</code><pre>b</pre>')).toBe(
      '<code>a</code><pre>b</pre>'
    );
  });

  test('keeps href on allowed links only, and drops onclick', () => {
    const out = sanitizeTelegramHtml('<a href="https://x.y" onclick="z">l</a>');
    expect(out).not.toContain('onclick');
    expect(out).toBe('<a href="https://x.y">l</a>');
  });

  test('escapes the href value', () => {
    const out = sanitizeTelegramHtml('<a href="https://x.y/?a=1&amp;b=2">l</a>');
    expect(out).toBe('<a href="https://x.y/?a=1&amp;b=2">l</a>');
  });

  test('tg-spoiler becomes a span with the spoiler class', () => {
    expect(sanitizeTelegramHtml('<tg-spoiler>x</tg-spoiler>')).toBe(
      '<span class="tg-spoiler">x</span>'
    );
  });

  test('escapes text nodes and turns newlines into line breaks', () => {
    expect(sanitizeTelegramHtml('a & b "q"')).toBe('a &amp; b &quot;q&quot;');
    expect(sanitizeTelegramHtml('a\nb')).toBe('a<br>b');
  });
});

describe('visibleLength', () => {
  test('counts UTF-16 units, so an emoji counts as 2', () => {
    expect(visibleLength('<b>سلام</b> 😀')).toBe(7);
  });

  test('counts decoded text, not markup', () => {
    expect(visibleLength('a &lt; b')).toBe(5);
  });
});

describe('wrapSelection', () => {
  test('wraps the selection and keeps it on the inner text', () => {
    expect(wrapSelection('hello', 0, 5, '<b>', '</b>')).toEqual({
      text: '<b>hello</b>',
      start: 3,
      end: 8,
    });
  });
});

describe('isAllowedLink', () => {
  test.each([
    ['https://a.b', true],
    ['http://x', true],
    ['tg://resolve?domain=x', true],
    ['javascript:alert(1)', false],
    ['ftp://x', false],
    ['data:text/html,x', false],
    ['not a url', false],
  ])('%s -> %s', (url, expected) => {
    expect(isAllowedLink(url)).toBe(expected);
  });
});
