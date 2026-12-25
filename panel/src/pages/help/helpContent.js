// The panel is served from /static, except by the development server (see configProvider.js).
const BASE = `${process.env.NODE_ENV === 'development' ? '' : '/static'}/help-content`;
const HOME = { operators: '/help', customers: '/guide' };

const load = async (file) => {
  const response = await fetch(`${BASE}/${file}`, { cache: 'no-cache' });
  if (!response.ok) throw new Error(`${file}: ${response.status}`);
  return response.text();
};

export const loadManifest = async () => {
  const manifest = JSON.parse(await load('manifest.json'));
  if (!Array.isArray(manifest?.pages)) throw new Error('manifest.json: no pages');
  return manifest;
};

/** The Persian files are wrapped in a <div dir="rtl"> for GitHub. */
export const stripWrapper = (text) =>
  text.replace(/^\s*<div dir="rtl">\s*\n/, '').replace(/\n<\/div>\s*$/, '\n');

export const loadPage = async (lang, path) => {
  const text = await load(`${lang}/${path}.md`);
  // the server answers a missing file with the panel's own page and status 200
  if (/^\s*<(!doctype|html)/i.test(text)) throw new Error(`${path}: missing`);
  return stripWrapper(text);
};

export const homeOf = (audience) => HOME[audience];

/** 'operators/how-to/a' -> '/help/how-to/a' */
export const addressOf = ({ path, audience }) => `${HOME[audience]}${path.slice(audience.length)}`;

/** The panel address for a link between help files, or null for any other link. */
export const linkFor = (fromPath, href, pages) => {
  if (/^([a-z][a-z0-9+.-]*:|\/\/)/i.test(href)) return null;
  const { pathname } = new URL(href, `http://help/${fromPath}`);
  const page = pages.find(({ path }) => pathname === `/${path}.md`);
  return page ? addressOf(page) : null;
};
