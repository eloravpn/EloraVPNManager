import HttpService from 'components/httpService';
import api from 'components/httpService/api';

export const getAutoMessages = () =>
  HttpService()
    .get(api.autoMessages)
    .then(({ data }) => data);

export const saveAutoMessage = (kind, payload) =>
  HttpService().put(`${api.autoMessages}/${kind}`, payload);

export const testAutoMessage = (kind, payload) =>
  HttpService()
    .post(`${api.autoMessages}/${kind}/test`, payload)
    .then(({ data }) => data);
