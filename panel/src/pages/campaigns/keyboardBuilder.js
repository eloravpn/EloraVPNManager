import { isAllowedLink } from './telegramHtml';

export const MAX_PER_ROW = 8;
export const MAX_BUTTONS = 100;

export const ACTIONS = [
  { id: 'buy_menu', label: 'Open buy menu' },
  { id: 'buy_service', label: 'Buy service' },
  { id: 'main_menu', label: 'Main menu' },
  { id: 'my_services', label: 'My services' },
  { id: 'link', label: 'Open link' }
];

// Only offered with a discount offer: the server fills in the customer's own code.
export const USE_CODE_ACTION = { id: 'use_code', label: 'Use discount code' };
export const USE_CODE_DATA = 'dc:use:{discount_code}';

export const usesCode = (rows) => rows.some((row) => row.some((b) => b.action === 'use_code'));

export const buttonToJson = ({ text, action, serviceId, url }) => {
  switch (action) {
    case 'use_code':
      return { text, callback_data: USE_CODE_DATA };
    case 'buy_menu':
      return { text, callback_data: 'buy_service' };
    case 'buy_service':
      return { text, callback_data: `buy_service_step_1:${serviceId}:0` };
    case 'main_menu':
      return { text, callback_data: 'main_menu:' };
    case 'my_services':
      return { text, callback_data: 'my_services:' };
    default:
      return { text, url };
  }
};

export const rowsToKeyboard = (rows) => {
  const keyboard = rows.filter((row) => row.length > 0).map((row) => row.map(buttonToJson));
  return keyboard.length > 0 ? keyboard : null;
};

// Callbacks we don't know come back as a link with an empty URL and a flag,
// so the composer can ask the admin to pick an action.
const rowFromJson = (button) => {
  const { text, url, callback_data: callback } = button;
  if (url) {
    return { text, action: 'link', url };
  }
  if (callback === USE_CODE_DATA) {
    return { text, action: 'use_code' };
  }
  if (callback === 'buy_service') {
    return { text, action: 'buy_menu' };
  }
  if (callback === 'main_menu:') {
    return { text, action: 'main_menu' };
  }
  if (callback === 'my_services:') {
    return { text, action: 'my_services' };
  }
  const step = /^buy_service_step_1:(\d+):\d+$/.exec(callback || '');
  if (step) {
    return { text, action: 'buy_service', serviceId: Number(step[1]) };
  }
  return { text, action: 'link', url: '', unknown: true };
};

export const keyboardToRows = (keyboard) => (keyboard || []).map((row) => row.map(rowFromJson));

const countButtons = (rows) => rows.reduce((sum, row) => sum + row.length, 0);

export const canAddRow = (rows) => countButtons(rows) < MAX_BUTTONS;

export const canAddButton = (rows, rowIndex) =>
  rows[rowIndex] !== undefined &&
  rows[rowIndex].length < MAX_PER_ROW &&
  countButtons(rows) < MAX_BUTTONS;

// First problem in the keyboard, or null. Mirrors the server's button rules.
export const buttonError = ({ text, action, serviceId, url, unknown }) => {
  const length = (text || '').trim().length;
  if (length < 1 || length > 64) return 'Button text must be 1 to 64 characters';
  if (unknown) return 'This button has an unknown action, pick a new one';
  if (action === 'buy_service' && !serviceId) return 'Pick a service for this button';
  if (action === 'link' && !isAllowedLink(url)) {
    return 'Link must start with http://, https:// or tg://';
  }
  return null;
};

export const rowsError = (rows) => {
  for (const row of rows) {
    for (const button of row) {
      const error = buttonError(button);
      if (error) return error;
    }
  }
  return null;
};
