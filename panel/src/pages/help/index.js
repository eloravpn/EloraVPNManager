import { Box, Button, List, ListItemButton, ListSubheader, Typography } from '@mui/material';
import { useLocalStorage } from 'hooks/useLocalStorage';
import useMe from 'hooks/useMe';
import { Fragment, useEffect, useRef, useState } from 'react';
import { useDispatch } from 'react-redux';
import { Link, useParams } from 'react-router-dom';
import { saveMe } from 'store/action/me';
import { tokens } from 'theme/tokens';
import Article from './Article';
import { addressOf, homeOf, linkFor, loadManifest, loadPage } from './helpContent';

const WORDS = {
  en: {
    title: 'Help',
    pages: 'Pages',
    loading: 'Loading…',
    failed: 'Help could not be loaded',
    retry: 'Retry',
    notFound: 'Page not found',
    toList: 'Back to the first page',
    'getting-started': 'Getting started',
    'how-to': 'How to',
    reference: 'Reference',
    concepts: 'Concepts'
  },
  fa: {
    title: 'راهنما',
    pages: 'فهرست صفحه‌ها',
    loading: 'در حال بارگذاری…',
    failed: 'راهنما بارگذاری نشد',
    retry: 'تلاش دوباره',
    notFound: 'صفحه پیدا نشد',
    toList: 'رفتن به صفحهٔ اول',
    'getting-started': 'شروع کار',
    'how-to': 'انجام کارها',
    reference: 'مرجع',
    concepts: 'مفهوم‌ها'
  }
};
const OTHER = { en: { lang: 'fa', name: 'فارسی' }, fa: { lang: 'en', name: 'English' } };
// The guide has no panel layout around it. index.css makes every <main> a full-height flex box.
const STANDALONE = { component: 'main', display: 'block', height: 'auto', mx: 'auto', p: 2 };

const HelpPages = ({ audience, lang, setLang }) => {
  const slug = useParams()['*'];
  const [manifest, setManifest] = useState(null);
  const [loaded, setLoaded] = useState({});
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [listOpen, setListOpen] = useState(false);
  const contentRef = useRef();
  const lastPath = useRef();

  const words = WORDS[lang];
  const pages = manifest?.pages.filter((item) => item.audience === audience) ?? [];
  // checked against the list before loading: the server never answers "missing"
  const page = slug ? pages.find((item) => item.path === `${audience}/${slug}`) : pages[0];
  const path = page?.path;
  const text = loaded.path === path && loaded.lang === lang ? loaded.text : null;
  const types = audience === 'operators' ? [...new Set(pages.map((item) => item.type))] : [null];

  useEffect(() => {
    let current = true;
    loadManifest().then(
      (data) => current && setManifest(data),
      () => current && setFailed(true)
    );
    return () => {
      current = false;
    };
  }, [attempt]);

  useEffect(() => {
    if (!path) return undefined;
    let current = true; // a slow earlier answer must not replace a newer page
    setFailed(false);
    loadPage(lang, path).then(
      (data) => current && setLoaded({ lang, path, text: data }),
      () => current && setFailed(true)
    );
    return () => {
      current = false;
    };
  }, [lang, path, attempt]);

  const shown = text !== null && path;
  useEffect(() => {
    if (!shown) return;
    if (lastPath.current && lastPath.current !== shown) {
      window.scrollTo(0, 0);
      contentRef.current.focus({ preventScroll: true });
    }
    lastPath.current = shown;
  }, [shown]);

  const retry = () => {
    setFailed(false);
    setAttempt(attempt + 1);
  };

  const renderContent = () => {
    if (manifest && !page)
      return (
        <>
          <Typography mb={2}>{words.notFound}</Typography>
          <Button component={Link} to={homeOf(audience)} variant="contained">
            {words.toList}
          </Button>
        </>
      );
    if (failed)
      return (
        <Box role="alert">
          <Typography mb={2}>{words.failed}</Typography>
          <Button variant="contained" onClick={retry}>
            {words.retry}
          </Button>
        </Box>
      );
    if (text === null) return <Typography role="status">{words.loading}</Typography>;
    return (
      <Article text={text} lang={lang} linkTo={(href) => linkFor(path, href, manifest.pages)} />
    );
  };

  return (
    <Box
      {...(audience === 'customers' && STANDALONE)}
      lang={lang}
      dir={lang === 'fa' ? 'rtl' : 'ltr'}
      typography="body1"
      color={tokens.ink}
      width="100%"
      maxWidth={1100}
      boxSizing="border-box"
    >
      <Box display="flex" flexWrap="wrap" alignItems="center" gap={1} mb={2}>
        <Typography variant="h4" component="div" sx={{ marginInlineEnd: 'auto' }}>
          {words.title}
        </Typography>
        <Button
          variant="outlined"
          aria-expanded={listOpen}
          onClick={() => setListOpen(!listOpen)}
          sx={{ display: { md: 'none' } }}
        >
          {words.pages}
        </Button>
        <Button
          variant="outlined"
          lang={OTHER[lang].lang}
          onClick={() => setLang(OTHER[lang].lang)}
        >
          {OTHER[lang].name}
        </Button>
      </Box>
      <Box display="flex" flexDirection={{ xs: 'column', md: 'row' }} gap={{ xs: 2, md: 4 }}>
        <Box
          component="nav"
          aria-label={words.pages}
          sx={{ display: { xs: listOpen ? 'block' : 'none', md: 'block' }, width: { md: 240 } }}
          flexShrink={0}
        >
          <List disablePadding>
            {types.map((type) => (
              <Fragment key={type}>
                {type && (
                  <ListSubheader component="div" disableSticky sx={{ background: 'none', px: 2 }}>
                    {words[type]}
                  </ListSubheader>
                )}
                {pages
                  .filter((item) => !type || item.type === type)
                  .map((item) => (
                    <ListItemButton
                      key={item.path}
                      component={Link}
                      to={addressOf(item)}
                      selected={item === page}
                      aria-current={item === page ? 'page' : undefined}
                      onClick={() => setListOpen(false)}
                      sx={{ textAlign: 'start', borderRadius: 1 }}
                    >
                      {item.title[lang]}
                    </ListItemButton>
                  ))}
              </Fragment>
            ))}
          </List>
        </Box>
        <Box ref={contentRef} tabIndex={-1} sx={{ flexGrow: 1, minWidth: 0, outline: 'none' }}>
          {renderContent()}
        </Box>
      </Box>
    </Box>
  );
};

// Customers have no profile: their browser remembers the language.
const CustomerGuide = () => {
  const [lang, setLang] = useLocalStorage('helpLang', 'fa', -1);
  return <HelpPages audience="customers" lang={lang} setLang={setLang} />;
};

const OperatorHelp = () => {
  const me = useMe();
  const dispatch = useDispatch();
  const [lang, setLang] = useState(me?.language ?? 'fa');

  const change = (language) => {
    setLang(language);
    // Reading goes on when the choice cannot be saved.
    dispatch(saveMe({ language })).catch(() => {});
  };
  return <HelpPages audience="operators" lang={lang} setLang={change} />;
};

const HelpPage = ({ audience }) =>
  audience === 'operators' ? <OperatorHelp /> : <CustomerGuide />;

export default HelpPage;
