import { visibleLength } from '../../campaigns/telegramHtml';

// Levels must start at 0, have strictly ascending from_count, and whole-number, non-negative points.
export const validateLevels = (levels) => {
  if (!Array.isArray(levels) || levels.length === 0) return 'Add at least one level.';

  for (let i = 0; i < levels.length; i++) {
    const { from_count: fromCount, points } = levels[i];
    if (!Number.isInteger(fromCount) || fromCount < 0)
      return `Level ${i + 1}: the friend count must be a whole number, 0 or more.`;
    if (!Number.isInteger(points) || points < 0 || points > 1000000)
      return `Level ${i + 1}: points must be a whole number from 0 to 1000000.`;
  }

  if (levels[0].from_count !== 0) return 'The first level must start at 0 friends.';

  for (let i = 1; i < levels.length; i++) {
    if (levels[i].from_count <= levels[i - 1].from_count)
      return `Level ${i + 1}: the friend count must be higher than level ${i}.`;
  }

  return null;
};

// Single pass over the template, so a substituted value is never re-expanded as a macro.
export const renderInvitePreview = (template, { firstName, link }) =>
  String(template ?? '')
    .split(/(\{first_name\}|\{invite_link\})/)
    .map((part) => {
      if (part === '{first_name}') return firstName;
      if (part === '{invite_link}') return link;
      return part;
    })
    .join('');

// Mirrors src/referral/settings.py, so the form can say what is wrong before saving.
// Python's quote also encodes !'()*, which encodeURIComponent leaves as they are.
const encode = (value) =>
  encodeURIComponent(value).replace(/[!'()*]/g, (c) => `%${c.charCodeAt(0).toString(16)}`);
const longestLink = `https://t.me/${'x'.repeat(32)}?start=${'9'.repeat(19)}`;

export const shareTextFits = (text) =>
  `https://t.me/share/url?url=${encode(longestLink)}&text=${encode(text)}`.length <= 2048;

export const inviteMessageFits = (message) => {
  const sent = String(message).split('{invite_link}').join('x'.repeat(64));
  const names = sent.split('{first_name}').length - 1;
  // a name is at most 32 characters: 192 once escaped, 64 once visible
  return [...sent].length + names * 180 <= 4096 && visibleLength(sent) <= 4096 - names * 64;
};
