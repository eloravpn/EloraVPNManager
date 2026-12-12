// Same URL the backend builds for each customer's share button.
export const sampleShareUrl = (link, shareText) =>
  `https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent(shareText)}`;
