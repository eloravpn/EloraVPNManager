// Sample user id 0 matches no user, so a forwarded test link credits nobody.
export const sampleInviteLink = (botName) => `https://t.me/${botName || 'BOT_USERNAME'}?start=0`;

// Same URL the backend builds for each customer's share button.
export const sampleShareUrl = (link, shareText) =>
  shareText.includes('{invite_link}')
    ? `https://t.me/share/url?url=${encodeURIComponent(
        shareText.split('{invite_link}').join(link)
      )}`
    : `https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent(
        shareText
      )}`;
