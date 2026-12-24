import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import Article from './Article';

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
  const { container } = show('# سلام\n\n```\ninstall.sh\n```', 'fa');
  expect(container.querySelector('article')).toHaveAttribute('dir', 'rtl');
  expect(container.querySelector('article')).toHaveAttribute('lang', 'fa');
  expect(container.querySelector('pre')).toHaveAttribute('dir', 'ltr');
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
