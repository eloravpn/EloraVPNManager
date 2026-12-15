import HttpService from 'components/httpService';
import api from 'components/httpService/api';

export const getOffer = (id) =>
  HttpService()
    .get(`${api.discounts}/${id}`)
    .then(({ data }) => data);

export const getOfferResults = (id) =>
  HttpService()
    .get(`${api.discounts}/${id}/results`)
    .then(({ data }) => data);

export const saveOffer = (id, payload) =>
  id
    ? HttpService().put(`${api.discounts}/${id}`, payload)
    : HttpService().post(api.discounts, payload);
