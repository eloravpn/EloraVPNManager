import { Fragment, memo, useEffect, useRef, useState } from 'react';
import { styled, useTheme } from '@mui/material/styles';
import useMediaQuery from '@mui/material/useMediaQuery';
import Box from '@mui/material/Box';
import MuiAppBar from '@mui/material/AppBar';
import List from '@mui/material/List';
import IconButton from '@mui/material/IconButton';
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import { Container, CssBaseline, ListItemButton, Toolbar, Drawer } from '@mui/material';
import MuiDrawer from '@mui/material/Drawer';
import ListSubheader from '@mui/material/ListSubheader';
import Typography from '@mui/material/Typography';
import { activePage, visibleGroups } from './MenuConfig';
import Item from './Item.js';
import CustomMenu from '../components/menu';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import CustomAvatar from '../components/avatar';
import { stringAvatar } from '../utils';
import { Menu } from '@mui/icons-material';
import useMe from 'hooks/useMe';
import { tokens } from 'theme/tokens';

const drawerWidth = 220;
// Collapsed rail: icon column only.
const railWidth = 65;
const color = tokens.primary;

const DrawerHeader = styled('div')(({ theme }) => ({
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'flex-end',
  padding: theme.spacing(0, 1),
  // necessary for content to be below app bar
  ...theme.mixins.toolbar
}));

const widthTransition = (theme) =>
  theme.transitions.create('width', {
    easing: theme.transitions.easing.sharp,
    duration: theme.transitions.duration.enteringScreen
  });

// The root's width is what the page lays out against; it follows `pinned` only. The paper's width
// follows `open`, so a hover peek on a collapsed rail widens the paper over the content instead of
// reflowing the whole page under the pointer.
const XsDrawer = styled(MuiDrawer, {
  shouldForwardProp: (prop) => prop !== 'open' && prop !== 'pinned'
})(({ theme, open, pinned }) => ({
  width: pinned ? drawerWidth : railWidth,
  flexShrink: 0,
  whiteSpace: 'nowrap',
  boxSizing: 'border-box',
  transition: widthTransition(theme),
  '& .MuiDrawer-paper': {
    width: open ? drawerWidth : railWidth,
    overflowX: 'hidden',
    transition: widthTransition(theme),
    ...(open &&
      !pinned && {
        boxShadow:
          'rgba(145, 158, 171, 0.24) 0px 0px 2px 0px, rgba(145, 158, 171, 0.24) 12px 0 24px -4px'
      })
  }
}));

const AppBar = styled(MuiAppBar)(({ theme }) => ({
  zIndex: theme.zIndex.drawer - 1,
  transition: widthTransition(theme),
  // Same tone as the page canvas, so the top bar reads as part of the page, not a separate strip.
  background: tokens.canvas,
  boxShadow: 'none',
  color: tokens.ink,
  border: 'none'
}));

// Defined at module level: creating a styled component inside render made React remount the
// whole nav list on every Sidebar render.
const FireNav = styled(List, {
  shouldForwardProp: (prop) => prop !== 'open'
})(({ open }) => ({
  '& .MuiListItemButton-root': {
    margin: '2px 8px',
    padding: '4px 12px',
    minHeight: 34,
    width: 'auto',
    borderRadius: 8,
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'flex-start',
    color: tokens.inkMuted
  },

  // Selection = brand colour on a light brand tint, the one place the nav spends purple.
  '& .MuiListItemButton-root.Mui-selected, & .MuiListItemButton-root.Mui-selected:hover': {
    color,
    backgroundColor: tokens.primaryTint
  },
  '& .Mui-selected .MuiListItemText-primary': {
    fontWeight: 600
  },
  '& .MuiTouchRipple-root': {
    color
  },

  '& .MuiListItemIcon-root': {
    minWidth: 0,
    marginRight: 12,
    color: 'inherit'
  },
  '& .MuiListItemText-root': {
    display: open ? '' : 'none',
    color: 'inherit'
  },
  // The theme gives body1 its own grey, which blocked the selected colour from inheriting.
  '& .MuiListItemText-primary': {
    color: 'inherit'
  }
}));

const Sidebar = (props) => {
  const { children, window } = props;
  const menuRef = useRef();
  const theme = useTheme();
  const location = useLocation();
  // Wide screens start expanded; tablets (sm to md) start on the icon rail to leave room for
  // content. Once the admin toggles it, their choice wins at every width.
  const isWide = useMediaQuery(theme.breakpoints.up('md'));
  const [userPinned, setUserPinned] = useState(null);
  const pinned = userPinned ?? isWide;
  const [peek, setPeek] = useState(false);
  const open = pinned || peek;
  const [openDraweMobile, setOpenDraweMobile] = useState(false);

  const togglePinned = () => {
    setPeek(false);
    setUserPinned(!pinned);
  };

  // The phone drawer is temporary: close it once a nav link has taken the admin somewhere.
  useEffect(() => {
    setOpenDraweMobile(false);
  }, [location.pathname]);

  const navigate = useNavigate();

  const handleLogout = () => {
    localStorage.clear();
    navigate('/login');
  };

  const current = activePage(location.pathname);
  const { username, full_name, role } = useMe();
  const name = full_name || username;

  const renderDrawer = ({ expanded, withToggle }) => (
    <>
      <DrawerHeader>
        {expanded && (
          <Box display="flex" alignItems="center" gap={1} mr="auto" pl={1}>
            <img
              src={`${process.env.PUBLIC_URL}/logo96.png`}
              alt=""
              width={28}
              height={28}
              style={{ borderRadius: 8 }}
            />
            <Typography variant="h6" component="span">
              Elora VPN
            </Typography>
          </Box>
        )}
        {withToggle && (
          <IconButton
            onClick={togglePinned}
            aria-label={pinned ? 'Collapse sidebar' : 'Expand sidebar'}
            aria-expanded={pinned}
          >
            {pinned ? <ChevronLeftIcon /> : <ChevronRightIcon />}
          </IconButton>
        )}
      </DrawerHeader>
      <FireNav open={expanded} component="nav" aria-label="Main">
        {visibleGroups(role).map(({ title, items }) => (
          <Fragment key={items[0].page}>
            {title && expanded && (
              <ListSubheader
                component="div"
                disableSticky
                sx={{ pl: 2.5, pt: 1, lineHeight: '20px', fontSize: '1.2rem', background: 'none' }}
              >
                {title}
              </ListSubheader>
            )}
            {items.map((item) => (
              <Item key={item.page} {...item} selected={item.page === current} />
            ))}
          </Fragment>
        ))}
      </FireNav>
      <Box mt="auto" p={1}>
        <ListItemButton
          component={Link}
          to="/profile"
          selected={location.pathname === '/profile'}
          aria-current={location.pathname === '/profile' ? 'page' : undefined}
          aria-label={`My profile, ${name}`}
          title={name}
          sx={{ gap: 1.5, px: 0.5, borderRadius: 2 }}
        >
          <CustomAvatar {...stringAvatar(username)} />
          {expanded && (
            <Box minWidth={0}>
              <Typography noWrap fontWeight={600}>
                {name}
              </Typography>
              <Typography variant="body2" color="text.secondary">
                {role === 'owner' ? 'Owner' : 'Admin'}
              </Typography>
            </Box>
          )}
        </ListItemButton>
      </Box>
    </>
  );

  const container = window !== undefined ? () => window().document.body : undefined;

  return (
    <>
      <CustomMenu
        ref={menuRef}
        items={[
          {
            id: 1,
            name: 'My profile',
            icon: 'account_circle',
            onClick: () => navigate('/profile')
          },
          {
            id: 2,
            name: 'Logout',
            icon: 'logout',
            color: tokens.error,
            onClick: handleLogout
          }
        ]}
      />
      <Box sx={{ display: 'flex', height: '100%' }}>
        <CssBaseline />
        <AppBar
          position="fixed"
          sx={{
            width: { xs: '100%', sm: `calc(100% - ${pinned ? drawerWidth : railWidth}px)` }
          }}
        >
          <Toolbar>
            <Box sx={{ display: { xs: 'flex', sm: 'none' } }}>
              <IconButton
                color="inherit"
                aria-label="Open navigation"
                aria-expanded={openDraweMobile}
                edge="start"
                sx={{ mr: 2 }}
                size="large"
                onClick={() => {
                  setOpenDraweMobile(!openDraweMobile);
                }}
              >
                <Menu color="secondary" />
              </IconButton>
            </Box>
            <Box sx={{ flexGrow: 1 }} />
            <IconButton
              disableRipple
              aria-label={`Account menu, signed in as ${username}`}
              title={username}
              aria-haspopup="menu"
              onClick={(e) => menuRef.current.changeStatus(e)}
            >
              <CustomAvatar {...stringAvatar(username)} />
            </IconButton>
          </Toolbar>
        </AppBar>

        {/* End Appbar */}

        <XsDrawer
          // Peek only for a real mouse: a tap on a touch rail would otherwise open and stick.
          onPointerEnter={(e) => !pinned && e.pointerType === 'mouse' && setPeek(true)}
          onPointerLeave={() => setPeek(false)}
          open={open}
          pinned={pinned}
          variant="permanent"
          sx={{
            display: { xs: 'none', sm: 'block' },
            '& .MuiDrawer-paper': {
              boxSizing: 'border-box'
            }
          }}
        >
          {renderDrawer({ expanded: open, withToggle: true })}
        </XsDrawer>

        <Drawer
          container={container}
          variant="temporary"
          open={openDraweMobile}
          onClose={() => setOpenDraweMobile(false)}
          sx={{
            display: { xs: 'block', sm: 'none' },
            '& .MuiDrawer-paper': {
              boxSizing: 'border-box',
              width: drawerWidth
            }
          }}
        >
          {renderDrawer({ expanded: true, withToggle: false })}
        </Drawer>

        <Container
          component="main"
          sx={{
            display: 'flex',
            flexDirection: 'column',
            // Lets the main column shrink beside the drawer instead of pushing the page wider.
            flexGrow: 1,
            minWidth: 0,
            p: { xs: 2, sm: 3, xl: 5 }
          }}
          maxWidth="fluid"
        >
          <DrawerHeader />
          {children}
        </Container>
      </Box>
    </>
  );
};

export default memo(Sidebar);
