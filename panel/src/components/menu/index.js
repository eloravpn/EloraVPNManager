import { Divider, Fade, ListItemIcon, ListItemText, Menu, MenuItem } from '@mui/material';
import React, { forwardRef, useId, useImperativeHandle } from 'react';
import Icon from '../icon';

const MenuCustom = forwardRef(({ items }, ref) => {
  const [anchorEl, setAnchorEl] = React.useState(null);
  // Unique per instance: the layout renders two menus, which used to share id="simple-menu".
  const menuId = useId();

  useImperativeHandle(ref, () => ({
    changeStatus(e) {
      handleClick(e);
    }
  }));

  const handleClick = (event) => {
    setAnchorEl(event.currentTarget);
  };

  const handleClose = () => {
    setAnchorEl(null);
  };

  return (
    <>
      <Menu
        id={menuId}
        anchorEl={anchorEl}
        keepMounted
        open={Boolean(anchorEl)}
        onClose={handleClose}
        PaperProps={{
          style: {
            minWidth: 200,
            boxShadow:
              'rgba(145, 158, 171, 0.24) 0px 0px 2px 0px, rgba(145, 158, 171, 0.24) -20px 20px 40px -4px',
            borderRadius: '12px'
          }
        }}
        TransitionComponent={Fade}
      >
        {!!items &&
          items?.flatMap(({ name, icon, color, disabled, onClick }, idx) => [
            // sets the destructive actions apart
            idx > 0 && color === 'red' && items[idx - 1].color !== 'red' && (
              <Divider key={`divider-${idx}`} />
            ),
            <MenuItem
              key={idx}
              disabled={disabled}
              onClick={(e) => {
                onClick(e);
                handleClose();
              }}
              sx={{
                marginX: 1,
                marginY: 0.5,
                borderRadius: '6px',
                minHeight: 'auto'
              }}
            >
              <ListItemIcon>
                <Icon color={color} size="20px">
                  {icon}
                </Icon>
              </ListItemIcon>
              <ListItemText>{name}</ListItemText>
            </MenuItem>
          ])}
      </Menu>
    </>
  );
});

export default MenuCustom;
