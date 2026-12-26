import { combineReducers } from 'redux';
import Me from './me';
import Theme from './theme';

export default combineReducers({
  me: Me,
  theme: Theme
});
