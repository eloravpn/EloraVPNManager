import { ListItemButton, ListItemIcon, ListItemText } from '@mui/material';
import { Link } from 'react-router-dom';
import Icon from '../components/icon';

// The row itself is the link: one focusable element per item, not a button inside an <a>.
const Item = ({ title, icon, page, selected }) => (
  <ListItemButton
    component={Link}
    to={page}
    selected={selected}
    aria-current={selected ? 'page' : undefined}
    // the collapsed rail shows icons only
    aria-label={title}
    title={title}
  >
    <ListItemIcon>
      <Icon size="22px" color="inherit">
        {icon}
      </Icon>
    </ListItemIcon>
    <ListItemText primary={title} />
  </ListItemButton>
);

export default Item;
