/** What to show beside a password field: a wrong password (400) or too many tries (429). */
export const passwordError = (error) => {
  const { status, data } = error?.response || {};
  const known = (status === 400 || status === 429) && typeof data?.detail === 'string';
  return known ? data.detail : null;
};
