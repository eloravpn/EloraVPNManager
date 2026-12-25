import config from 'config';

const key = () => `${config.appPrefix}_appData`;

const read = () => {
  try {
    return JSON.parse(localStorage.getItem(key()))?.value || {};
  } catch (error) {
    return {};
  }
};

export const readToken = () => read().token;

/** The server ends every older login when a password changes, and answers with a new token. */
export const saveToken = (token) =>
  localStorage.setItem(key(), JSON.stringify({ value: { ...read(), token }, expiry: -1 }));
