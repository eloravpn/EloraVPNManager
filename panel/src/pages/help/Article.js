import { Box, Link } from '@mui/material';
import Markdown from 'markdown-to-jsx';
import { Link as RouterLink } from 'react-router-dom';
import { tokens } from 'theme/tokens';

const styles = {
  color: tokens.ink,
  fontSize: '1.6rem', // the root font is 10px
  lineHeight: 1.8,
  maxWidth: '75ch',
  overflowWrap: 'anywhere',
  '& h1': { fontSize: '2.6rem', lineHeight: 1.4, m: 0, mb: 2 },
  '& h2': { fontSize: '2rem', lineHeight: 1.5, mt: 4, mb: 1 },
  '& h3': { fontSize: '1.7rem', lineHeight: 1.5, mt: 3, mb: 1 },
  '& p, & ul, & ol, & blockquote': { mt: 0, mb: 2 },
  '& ul, & ol': { paddingInlineStart: '2.4rem' },
  '&[lang=fa] ol': { listStyleType: 'persian' },
  '& li': { mb: 0.5 },
  '& blockquote': { mx: 0, px: 2, py: 1, bgcolor: tokens.primaryTint, borderRadius: 1 },
  '& blockquote > :last-child': { mb: 0 },
  '& code': { bgcolor: tokens.subtle, borderRadius: 0.5, px: 0.5, fontSize: '0.9em' },
  '& pre': { bgcolor: tokens.subtle, borderRadius: 1, p: 2, overflowX: 'auto', textAlign: 'left' },
  '& pre code': { p: 0 },
  '& table': { borderCollapse: 'collapse', width: '100%' },
  '& th, & td': {
    border: `1px solid ${tokens.border}`,
    p: 1,
    textAlign: 'start',
    verticalAlign: 'top',
    overflowWrap: 'normal'
  }
};

const Pre = (props) => <pre {...props} dir="ltr" />;
const Code = (props) => <code {...props} dir="ltr" />;

const Table = (props) => (
  <Box sx={{ overflowX: 'auto', mb: 2 }}>
    <table {...props} />
  </Box>
);

const HelpLink = ({ href = '', linkTo, children }) => {
  const to = linkTo(href);
  const target = to
    ? { component: RouterLink, to }
    : { href, target: '_blank', rel: 'noopener noreferrer' };
  return (
    // index.css removes underlines and colour from every link with !important
    <Link {...target} sx={{ color: tokens.primary, textDecoration: 'underline !important' }}>
      {children}
    </Link>
  );
};

const Article = ({ text, lang, linkTo }) => (
  <Box component="article" lang={lang} dir={lang === 'fa' ? 'rtl' : 'ltr'} sx={styles}>
    <Markdown
      options={{
        disableParsingRawHTML: true,
        forceBlock: true,
        overrides: {
          a: { component: HelpLink, props: { linkTo } },
          pre: Pre,
          code: Code,
          table: Table
        }
      }}
    >
      {text}
    </Markdown>
  </Box>
);

export default Article;
