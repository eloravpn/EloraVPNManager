import { getMe, updateMe } from 'services/adminService';
import { setPreferences } from 'utils/preferences';
import { readToken } from 'utils/session';
import { SET_ME } from '../../types';

/** null when someone signs out. */
export const setMe = (me) => {
  setPreferences(me);
  return { type: SET_ME, payload: me };
};

export const loadMe = () => async (dispatch) => {
  const token = readToken();
  const me = await getMe();
  // someone else signed in while the answer was on its way
  if (readToken() === token) dispatch(setMe(me));
};

export const saveMe = (values) => async (dispatch) => {
  dispatch(setMe(await updateMe(values)));
};
