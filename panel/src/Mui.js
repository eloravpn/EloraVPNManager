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
    h4: {
      fontWeight: 700
    },
    body1: {
      fontWeight: 500,
      color: tokens.inkMuted
    }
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
    danger: { main: '#f5ae16E6' },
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
            height: '24px'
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
            color: 'rgb(17, 141, 87)'
          }
        },
        {
          props: { variant: 'chip', color: 'secondary' },
          style: {
            background: 'rgba(145, 158, 171, 0.16)',
            color: 'rgb(99, 115, 129)'
          }
        },
        {
          props: { variant: 'chip', color: 'danger' },
          style: {
            background: 'rgba(255, 171, 0, 0.16)',
            color: 'rgb(183, 110, 0)'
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
            duration: 1500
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
