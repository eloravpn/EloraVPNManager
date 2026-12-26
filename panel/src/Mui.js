import { GlobalStyles } from '@mui/material';
import { cssVars, tokens } from 'theme/tokens';
import { createTheme, ThemeProvider } from '@mui/material/styles';
import { LocalizationProvider } from '@mui/x-date-pickers';
import { AdapterDayjs } from '@mui/x-date-pickers/AdapterDayjs';
import 'dayjs/locale/en-gb';
import { memo } from 'react';
import { Toaster } from 'react-hot-toast';
/* If use RTL use bottom code */

// const jss = create({
//   plugins: [...jssPreset().plugins, rtl()],
// });

// RTL
// const cacheRtl = createCache({
//   key: "muirtl",
//   stylisPlugins: [prefixer, rtlPlugin],
// });

const theme = createTheme({
  typography: {
    fontFamily: [
      'public-sans',
      ' -apple-system',
      'Segoe UI',
      'Helvetica',
      'Arial',
      'sans-serif',
      'Apple Color Emoji',
      'Segoe UI Emoji',
      'Segoe UI Symbol'
    ].join(','),
    fontSize: 20,
    fontWeight: 500,
    // Whole sizes; the root is 10px, see index.css.
    h4: { fontSize: '2.4rem', lineHeight: 1.3, fontWeight: 600 },
    h5: { fontSize: '2rem', lineHeight: 1.3, fontWeight: 600 },
    h6: { fontSize: '1.6rem', lineHeight: 1.4, fontWeight: 600 },
    subtitle2: { fontSize: '1.3rem', fontWeight: 500 },
    body1: { fontSize: '1.4rem' },
    body2: { fontSize: '1.3rem' },
    caption: { fontSize: '1.2rem', lineHeight: 1.5 },
    overline: { fontSize: '1.3rem', fontWeight: 600, textTransform: 'none', letterSpacing: 0 },
    button: { fontSize: '1.4rem', fontWeight: 600, textTransform: 'none', letterSpacing: 0 }
  },
  palette: {
    mode: 'light',
    // Solid values: the old 0.9 alpha made every primary/secondary surface depend on what sat
    // behind it, so contrast changed from screen to screen.
    primary: { main: tokens.primary, dark: tokens.primaryDark },
    secondary: { main: tokens.inkMuted },
    success: { main: tokens.success },
    // #f7474a was 3.2:1 on white, too light for error text and helper messages.
    error: { main: tokens.error },
    warning: { main: tokens.warning },
    info: { main: tokens.info },
    danger: { main: tokens.attention },
    text: { primary: tokens.ink, secondary: tokens.inkMuted },
    background: { default: tokens.canvas, paper: tokens.surface },
    divider: tokens.border
  },
  components: {
    MuiChip: {
      variants: [
        {
          props: { variant: 'chip' },
          style: {
            borderRadius: 6,
            padding: '0px 6px',
            height: '24px',
            fontSize: '1.2rem'
          }
        },
        {
          props: { variant: 'chip', color: 'info' },
          style: {
            background: 'rgba(0, 184, 217, 0.16)',
            color: 'rgb(0, 108, 156)'
          }
        },
        {
          props: { variant: 'chip', color: 'success' },
          style: {
            background: 'rgba(34, 197, 94, 0.16)',
            color: tokens.success
          }
        },
        {
          props: { variant: 'chip', color: 'secondary' },
          style: {
            background: 'rgba(145, 158, 171, 0.16)',
            color: '#4F5D69'
          }
        },
        {
          props: { variant: 'chip', color: 'primary' },
          style: {
            background: tokens.primaryTint,
            color: tokens.primaryDark
          }
        },
        {
          props: { variant: 'chip', color: 'warning' },
          style: {
            background: 'rgba(255, 171, 0, 0.16)',
            color: '#7A4A00'
          }
        },
        {
          props: { variant: 'chip', color: 'error' },
          style: {
            background: 'rgba(255, 86, 48, 0.16)',
            color: 'rgb(183, 29, 24)'
          }
        }
      ]
    },
    MuiMenuItem: {
      styleOverrides: {
        root: {
          '&.Mui-selected': {
            borderRadius: 5,
            color: '#000',
            margin: 2
          }
        }
      }
    }
  }
});

const Mui = (props) => {
  return (
    <LocalizationProvider dateAdapter={AdapterDayjs} adapterLocale={'en-gb'}>
      <ThemeProvider theme={theme}>
        <Toaster
          toastOptions={{
            // Define default options
            className: '',
            duration: 1500,
            error: { duration: 5000 }
          }}
        />
        <GlobalStyles styles={{ ':root': cssVars }} />
        {/* RTL CODE HERE */}
        {/* <StylesProvider jss={jss}> */}
        {/* <div dir="rtl"> */}
        {props.children}
        {/* </div> */}
        {/* </StylesProvider> */}
      </ThemeProvider>
    </LocalizationProvider>
  );
};
export default memo(Mui);
