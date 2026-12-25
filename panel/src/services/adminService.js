import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import { latinDigits } from 'utils/latinDigits';
import { saveToken } from 'utils/session';

const body = ({ data }) => data;
const confirmation = (password) => ({ current_password: latinDigits(password) });

export const getMe = () => HttpService().get(api.me).then(body);

export const updateMe = (values) => HttpService().put(api.me, values).then(body);

/** Ends every other login; this one goes on with the new token. */
export const changePassword = (password, newPassword) =>
  HttpService()
    .post(`${api.me}/password`, {
      ...confirmation(password),
      new_password: latinDigits(newPassword)
    })
    .then(({ data }) => saveToken(data.access_token));

/** Ends this login too. */
export const signOutEverywhere = () => HttpService().post(`${api.me}/sign-out-everywhere`);

const linkUrl = (adminId) =>
  adminId ? `${api.admins}/${adminId}/telegram-link` : `${api.me}/telegram-link`;

/** A one-time link; without an id, for the signed-in admin. */
export const createTelegramLink = (password, adminId) =>
  HttpService().post(linkUrl(adminId), confirmation(password)).then(body);

export const removeTelegramLink = (adminId) => HttpService().delete(linkUrl(adminId)).then(body);

/** Answers { admin, temporary_password }. */
export const createAdmin = (values, password) =>
  HttpService()
    .post(`${api.admins}/`, { ...values, ...confirmation(password) })
    .then(body);

/** The password is needed only when the role changes. */
export const updateAdmin = (id, values, password) =>
  HttpService()
    .put(`${api.admins}/${id}`, { ...values, ...(password && confirmation(password)) })
    .then(body);

/** Answers { admin, temporary_password }. */
export const resetAdminPassword = (id, password) =>
  HttpService().post(`${api.admins}/${id}/reset-password`, confirmation(password)).then(body);
