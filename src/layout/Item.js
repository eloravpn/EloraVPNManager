import { useState } from 'react';
import { ExpandLess, ExpandMore } from '@mui/icons-material';
import { Collapse, List, ListItemButton, ListItemIcon, ListItemText } from '@mui/material';
import SubMenu from './SubMenu';
import { Link, useLocation } from 'react-router-dom';
import Icon from '../components/icon';

const Item = ({ title, icon, submenu, color, page }) => {
  const location = useLocation();

  const [listMenu, setListMenu] = useState(false);

  const handleClick = () => {
    setListMenu(!listMenu);
  };

  return (
    <>
      {page ? (
        // The row itself is the link: one focusable element per item, not a button inside an <a>.
        <ListItemButton
          component={Link}
          to={page}
          selected={location.pathname === `/${page}`}
          aria-current={location.pathname === `/${page}` ? 'page' : undefined}
        >
          <ListItemIcon>
            <Icon size="30px">{icon}</Icon>
          </ListItemIcon>
          <ListItemText primary={title} />
        </ListItemButton>
      ) : (
        <>
          <ListItemButton onClick={handleClick} aria-expanded={listMenu}>
            <ListItemIcon>
              <Icon size="30px">{icon}</Icon>
            </ListItemIcon>
            <ListItemText primary={title} />
            {listMenu ? <ExpandLess /> : <ExpandMore />}
          </ListItemButton>
          <Collapse in={listMenu}>
            <List component="div" disablePadding className="">
              {!!submenu &&
                submenu.map(({ page, icon, title, submenu }, idx) => (
                  <SubMenu
                    title={title}
                    icon={icon}
                    color={color}
                    key={idx}
                    page={page}
                    submenu={submenu}
                    onMenu={setListMenu}
                  />
                ))}
            </List>
          </Collapse>
        </>
      )}
    </>
  );
};

export default Item;
