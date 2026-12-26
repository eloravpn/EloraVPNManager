import { SET_ME } from '../../types';

/** The signed-in admin as `GET /admin/me` answers, or null before it has. */
const MeReducer = (state = null, action) => (action.type === SET_ME ? action.payload : state);

export default MeReducer;
