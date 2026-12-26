import axios from 'axios';
import toast from 'react-hot-toast';
import config from '../../config';

/** Fired when an answer shows that the signed-in admin's rights are not what the panel thinks. */
export const ADMIN_CHANGED = 'elora:admin-changed';

const RIGHTS_ANSWERS = ['password_change_required', 'Only owners can do this'];

const HttpService = () => {
  var user = localStorage.getItem(`${config.appPrefix}_appData`);
  user = JSON.parse(user);
  const instancs = axios.create({
    baseURL: config?.urlApi,
    headers: {
      'X-Platform': 'APP',
      'Content-Type': 'application/json',
      'X-Requested-With': 'XMLHttpRequest',
      Authorization: `Bearer ${user?.value?.token}`
    }
  });
  instancs.interceptors.response.use(
    (response) => {
      return response;
    },
    (error) => {
      // Network failures have no `response`; reading `.status` off it used to throw a TypeError
      // here, so the network toast below never showed.
      // At sign-in a 401 is a wrong password: a reload would erase the message.
      if (error?.response?.status === 401 && error.config?.url !== '/admin/token') {
        localStorage.clear();
        window.location.reload();
      }
      const { status, data } = error?.response || {};
      if (status === 403 && RIGHTS_ANSWERS.includes(data?.detail))
        window.dispatchEvent(new Event(ADMIN_CHANGED));
      // One shared id so parallel failing requests show a single toast, not one each.
      // `quiet` is for a caller that shows the error itself
      if (error.code === 'ERR_NETWORK' && !error.config?.quiet)
        toast.error('Cannot reach the server. Check your connection and try again.', {
          id: 'network-error'
        });

      return Promise.reject(error);
    }
  );
  return instancs;
};

export default HttpService;
