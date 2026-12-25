import HttpService from 'components/httpService';
import api from 'components/httpService/api';

export const getReferralSettings = () => {
  return new Promise((res, rej) => {
    HttpService()
      .get(api.referralSettings)
      .then(({ data }) => {
        res(data);
      })
      .catch((err) => rej(err));
  });
};

export const saveReferralSettings = (values) => {
  return new Promise((res, rej) => {
    HttpService()
      .put(api.referralSettings, values)
      .then(({ data }) => {
        res(data);
      })
      .catch((err) => rej(err));
  });
};

/** The part of the invite settings every admin may read. */
export const getInviteText = () =>
  HttpService()
    .get(api.campaignInviteText)
    .then(({ data }) => data);

export const getInviteBotName = () =>
  HttpService()
    .get(api.campaignInviteBot)
    .then(({ data }) => data.bot_user_name);
