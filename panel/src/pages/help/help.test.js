import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import AppRoutes from 'routes';
import { getMe, updateMe } from 'services/adminService';
import { ADMIN, renderWithStore } from 'testUtils';
import Article from './Article';
import HelpPage from '.';
import { linkFor, stripWrapper } from './helpContent';

// ES modules, which this Jest cannot load; nothing here calls the API
jest.mock('axios', () => ({}));
jest.mock('services/adminService');

const show = (text, lang = 'en', linkTo = () => null) =>
  render(
    <MemoryRouter>
      <Article text={text} lang={lang} linkTo={linkTo} />
    </MemoryRouter>
  );

test('a table renders as a table', () => {
  show('| Field | Use |\n|---|---|\n| Bank | Name |');
  expect(screen.getByRole('table')).toBeInTheDocument();
  expect(screen.getByRole('cell', { name: 'Bank' })).toBeInTheDocument();
});

test('Persian is right-to-left and code stays left-to-right', () => {
  const { container } = show('# سلام\n\n```\nelora help\n```', 'fa');
  expect(container.querySelector('article')).toHaveAttribute('dir', 'rtl');
  expect(container.querySelector('article')).toHaveAttribute('lang', 'fa');
  expect(container.querySelector('pre')).toHaveAttribute('dir', 'ltr');
});

test('a command inside a Persian sentence keeps its slash in front', () => {
  show('برای ربات `/start` بفرستید.', 'fa');
  expect(screen.getByText('/start')).toHaveAttribute('dir', 'ltr');
});

test('raw HTML is not rendered', () => {
  const { container } = show('text <img src="x" onerror="alert(1)"> end');
  expect(container.querySelector('img')).toBeNull();
});

test('help links stay in the panel, other links open a new tab', () => {
  show('[Next](next.md) and [Site](https://example.com)', 'en', (href) =>
    href === 'next.md' ? '/help/how-to/next' : null
  );
  expect(screen.getByRole('link', { name: 'Next' })).toHaveAttribute('href', '/help/how-to/next');
  const site = screen.getByRole('link', { name: 'Site' });
  expect(site).toHaveAttribute('target', '_blank');
  expect(site).toHaveAttribute('rel', 'noopener noreferrer');
});

test('wrapper is removed, also with Windows line endings', () => {
  expect(stripWrapper('<div dir="rtl">\r\n\r\n# الف\r\n\r\n</div>\r\n').trim()).toBe('# الف');
  expect(stripWrapper('# A').trim()).toBe('# A');
});

test('links between help files become panel addresses', () => {
  const pages = [
    { path: 'operators/how-to/a', audience: 'operators' },
    { path: 'operators/reference/b', audience: 'operators' },
    { path: 'customers/top-up', audience: 'customers' }
  ];
  const from = 'operators/how-to/a';
  expect(linkFor(from, '../reference/b.md', pages)).toBe('/help/reference/b');
  expect(linkFor(from, '../../customers/top-up.md', pages)).toBe('/guide/top-up');
  expect(linkFor(from, 'https://example.com', pages)).toBeNull();
  expect(linkFor(from, 'gone.md', pages)).toBeNull();
});

const page = (path, type, en, fa) => ({
  path,
  audience: path.split('/')[0],
  type,
  title: { en, fa },
  covers: []
});
const MANIFEST = JSON.stringify({
  pages: [
    page('operators/how-to/a', 'how-to', 'Operator A', 'اپراتور الف'),
    page('operators/reference/b', 'reference', 'Operator B', 'اپراتور ب'),
    page('customers/top-up', 'guide', 'Top up', 'افزایش موجودی')
  ]
});
const PANEL_HTML = '<!doctype html><html><body>panel</body></html>';

/** The server answers a missing file with the panel's own page and status 200. */
const serve = (files) => {
  global.fetch = jest.fn((url) => {
    const body = files[url.replace('/static/help-content/', '')] ?? PANEL_HTML;
    return Promise.resolve(body).then((text) => ({ ok: true, text: async () => text }));
  });
};
const FILES = {
  'manifest.json': MANIFEST,
  'fa/customers/top-up.md': '<div dir="rtl">\n\n# شارژ\n\n</div>\n',
  'en/customers/top-up.md': '# Topping up',
  'en/operators/how-to/a.md': '# Page A',
  'en/operators/reference/b.md': '# Page B'
};
const fetched = () => global.fetch.mock.calls.map(([url]) => url);

const open = (address, me = { ...ADMIN, language: 'en' }) =>
  renderWithStore(
    <Routes>
      <Route path="help/*" element={<HelpPage audience="operators" />} />
      <Route path="guide/*" element={<HelpPage audience="customers" />} />
    </Routes>,
    { me, path: address }
  );
const setLanguage = (value) =>
  localStorage.setItem('elora_helpLang', JSON.stringify({ value, expiry: -1 }));

describe('help page', () => {
  beforeEach(() => {
    window.appConfig = { BASE_PREFIX: 'elora' };
    window.scrollTo = jest.fn();
    localStorage.clear();
    serve(FILES);
  });

  test('the guide lists customer pages only and has no way into the panel', async () => {
    setLanguage('en');
    open('/guide');
    expect(await screen.findByRole('heading', { name: 'Topping up' })).toBeInTheDocument();
    expect(screen.queryByText('Operator A')).toBeNull();
    const links = screen.getAllByRole('link').map((link) => link.getAttribute('href'));
    expect(links).toEqual(['/guide/top-up']);
    expect(screen.getByRole('link', { name: 'Top up' })).toHaveAttribute('aria-current', 'page');
  });

  test('Persian comes first, and switching keeps the page and is remembered', async () => {
    open('/guide/top-up');
    expect(await screen.findByRole('heading', { name: 'شارژ' })).toBeInTheDocument();
    expect(fetched()).toContain('/static/help-content/fa/customers/top-up.md');
    await userEvent.click(screen.getByRole('button', { name: 'English' }));
    expect(await screen.findByRole('heading', { name: 'Topping up' })).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem('elora_helpLang')).value).toBe('en');
    global.fetch.mock.calls.forEach(([, options]) =>
      expect(options).toEqual({ cache: 'no-cache' })
    );
  });

  test.each(['/guide/nope', '/guide/how-to/a'])('%s is not found', async (address) => {
    setLanguage('en');
    open(address);
    expect(await screen.findByText('Page not found')).toBeInTheDocument();
    expect(fetched().filter((url) => url.endsWith('.md'))).toEqual([]);
  });

  test('a list that is not JSON can be retried', async () => {
    setLanguage('en');
    serve({});
    open('/guide');
    expect(await screen.findByText('Help could not be loaded')).toBeInTheDocument();
    serve(FILES);
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('heading', { name: 'Topping up' })).toBeInTheDocument();
  });

  test('help for operators opens in the language of the admin, and the switch saves it', async () => {
    setLanguage('fa');
    updateMe.mockResolvedValue({ ...ADMIN, language: 'fa' });
    const { store } = open('/help');
    expect(await screen.findByRole('heading', { name: 'Page A' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'فارسی' }));
    expect(updateMe).toHaveBeenCalledWith({ language: 'fa' });
    await waitFor(() => expect(store.getState().me.language).toBe('fa'));
    expect(fetched()).toContain('/static/help-content/fa/operators/how-to/a.md');
  });

  test('the page switches even when the language is not saved', async () => {
    updateMe.mockRejectedValue(new Error('down'));
    open('/help', { ...ADMIN, language: 'fa' });
    await userEvent.click(await screen.findByRole('button', { name: 'English' }));
    expect(await screen.findByRole('heading', { name: 'Page A' })).toBeInTheDocument();
  });

  test('the guide for customers never asks for an admin', async () => {
    open('/guide', null);
    await userEvent.click(await screen.findByRole('button', { name: 'English' }));
    expect(await screen.findByRole('heading', { name: 'Topping up' })).toBeInTheDocument();
    expect(getMe).not.toHaveBeenCalled();
    expect(updateMe).not.toHaveBeenCalled();
  });

  test("the panel's own HTML is never shown as a page", async () => {
    setLanguage('en');
    serve({ 'manifest.json': MANIFEST });
    open('/guide');
    expect(await screen.findByText('Help could not be loaded')).toBeInTheDocument();
    expect(screen.queryByText(/doctype/)).toBeNull();
  });

  test('a slow earlier page never replaces the newer one', async () => {
    setLanguage('en');
    let finishA;
    serve({ ...FILES, 'en/operators/how-to/a.md': new Promise((done) => (finishA = done)) });
    open('/help');
    await userEvent.click(await screen.findByRole('link', { name: 'Operator B' }));
    expect(await screen.findByRole('heading', { name: 'Page B' })).toBeInTheDocument();
    await act(async () => finishA('# Page A'));
    expect(screen.getByRole('heading', { name: 'Page B' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Page A' })).toBeNull();
  });

  test('opening another page moves to its start', async () => {
    setLanguage('en');
    open('/help');
    await screen.findByRole('heading', { name: 'Page A' });
    expect(window.scrollTo).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('link', { name: 'Operator B' }));
    const heading = await screen.findByRole('heading', { name: 'Page B' });
    await waitFor(() => expect(document.activeElement).toContainElement(heading));
    expect(window.scrollTo).toHaveBeenCalledWith(0, 0);
  });

  test('without a login, help asks for one and the guide opens', async () => {
    setLanguage('en');
    const help = render(
      <MemoryRouter initialEntries={['/help']}>
        <AppRoutes />
      </MemoryRouter>
    );
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    help.unmount();
    const guide = render(
      <MemoryRouter initialEntries={['/guide']}>
        <AppRoutes />
      </MemoryRouter>
    );
    expect(
      await within(guide.container).findByRole('heading', { name: 'Topping up' })
    ).toBeInTheDocument();
  });
});
