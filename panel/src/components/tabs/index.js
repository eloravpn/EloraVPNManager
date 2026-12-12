import { Tab, TabScrollButton } from '@mui/material';
import TabsMD from '@mui/material/Tabs';
import { styled } from '@mui/material/styles';

const StyledTabs = styled((props) => <TabsMD {...props} />)({});

const StyledTab = styled((props) => <Tab disableRipple {...props} />)(({ theme }) => ({
  textTransform: 'none',
  fontSize: theme.typography.pxToRem(16),
  color: '#000',
  '&.Mui-selected': {
    color: '#000'
  },
  '&.Mui-focusVisible': {
    backgroundColor: 'rgba(100, 95, 228, 0.32)'
  }
}));

const ScrollButton = (props) => (
  <TabScrollButton
    {...props}
    aria-label={props.direction === 'left' ? 'Scroll tabs left' : 'Scroll tabs right'}
  />
);

// Pass panelId when the page renders a role="tabpanel" with that id.
const Tabs = ({ name, value, tabs, onChange, label = 'Sections', panelId }) => {
  return (
    <StyledTabs
      value={value}
      onChange={onChange}
      variant="scrollable"
      scrollButtons
      allowScrollButtonsMobile
      aria-label={label}
      ScrollButtonComponent={ScrollButton}
    >
      {tabs.map((tab, idx) => (
        <StyledTab
          name={name}
          label={tab.name}
          key={idx}
          value={tab.id}
          id={panelId && `${panelId}-${tab.id}`}
          aria-controls={panelId && tab.id === value ? panelId : undefined}
        />
      ))}
    </StyledTabs>
  );
};

Tabs.defaultProps = {
  value: null,
  tabs: []
};

export default Tabs;
