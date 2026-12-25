import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import { saveToken } from 'utils/session';

const body = ({ data }) => data;

export const getMe = () => HttpService().get(api.me).then(body);

export const updateMe = (values) => HttpService().put(api.me, values).then(body);

/** Ends every other login; this one goes on with the new token. */
export const changePassword = (current_password, new_password) =>
  HttpService()
    .post(`${api.me}/password`, { current_password, new_password })
    .then(({ data }) => saveToken(data.access_token));

/** Ends this login too. */
export const signOutEverywhere = () => HttpService().post(`${api.me}/sign-out-everywhere`);

const linkUrl = (adminId) =>
  adminId ? `${api.admins}/${adminId}/telegram-link` : `${api.me}/telegram-link`;

/** A one-time link; without an id, for the signed-in admin. */
export const createTelegramLink = (current_password, adminId) =>
  HttpService().post(linkUrl(adminId), { current_password }).then(body);

export const removeTelegramLink = (adminId) => HttpService().delete(linkUrl(adminId)).then(body);
