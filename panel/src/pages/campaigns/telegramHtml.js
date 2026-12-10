// Telegram HTML sanitizer for the campaign preview. Everything that is not an
// allowed tag is shown as escaped text, so admin-typed markup never runs.

const ALLOWED_TAGS = new Set([
  'b',
  'strong',
  'i',
  'em',
  'u',
  'ins',
  's',
  'strike',
  'del',
  'code',
  'pre',
  'blockquote',
  'a',
  'tg-spoiler'
]);

const LINK_PROTOCOLS = ['http:', 'https:', 'tg:'];

const parse = (html) => new DOMParser().parseFromString(`<body>${html}</body>`, 'text/html');

const escapeText = (text) =>
  text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const asLines = (escaped) => escaped.replace(/\n/g, '<br>');

export const isAllowedLink = (url) => {
  try {
    return LINK_PROTOCOLS.includes(new URL(url).protocol);
  } catch (error) {
    return false;
  }
};

const render = (node) => {
  if (node.nodeType === Node.TEXT_NODE) {
    return asLines(escapeText(node.textContent));
  }
  if (node.nodeType !== Node.ELEMENT_NODE) {
    return '';
  }

  const tag = node.tagName.toLowerCase();
  if (!ALLOWED_TAGS.has(tag)) {
    // show the admin what they typed, as text only
    return asLines(escapeText(node.outerHTML));
  }

  const children = Array.from(node.childNodes).map(render).join('');
  if (tag === 'tg-spoiler') {
    return `<span class="tg-spoiler">${children}</span>`;
  }
  if (tag === 'a') {
    const href = node.getAttribute('href');
    if (href && isAllowedLink(href)) {
      return `<a href="${escapeText(href)}">${children}</a>`;
    }
    return children;
  }
  return `<${tag}>${children}</${tag}>`;
};

export const sanitizeTelegramHtml = (html) =>
  Array.from(parse(html).body.childNodes).map(render).join('');

// Same parse as the sanitizer, so the count matches what the bot will send.
// textContent.length counts UTF-16 units, the same unit Telegram uses.
export const visibleLength = (html) => parse(html).body.textContent.length;

export const wrapSelection = (text, start, end, open, close) => {
  const inner = text.slice(start, end);
  return {
    text: text.slice(0, start) + open + inner + close + text.slice(end),
    start: start + open.length,
    end: start + open.length + inner.length
  };
};
