import {
  ACTIONS,
  MAX_PER_ROW,
  MAX_BUTTONS,
  buttonToJson,
  rowsToKeyboard,
  keyboardToRows,
  canAddButton,
  canAddRow,
  buttonError,
  rowsError,
  USE_CODE_DATA,
  usesCode
} from './keyboardBuilder';

describe('keyboardBuilder', () => {
  test('lists the five bot actions', () => {
    expect(ACTIONS.map((a) => a.id)).toEqual([
      'buy_menu',
      'buy_service',
      'main_menu',
      'my_services',
      'link'
    ]);
  });

  test('maps each action to its callback or link', () => {
    expect(buttonToJson({ text: 'T', action: 'buy_menu' })).toEqual({
      text: 'T',
      callback_data: 'buy_service'
    });
    expect(buttonToJson({ text: 'T', action: 'buy_service', serviceId: 3 })).toEqual({
      text: 'T',
      callback_data: 'buy_service_step_1:3:0'
    });
    expect(buttonToJson({ text: 'T', action: 'main_menu' })).toEqual({
      text: 'T',
      callback_data: 'main_menu:'
    });
    expect(buttonToJson({ text: 'T', action: 'my_services' })).toEqual({
      text: 'T',
      callback_data: 'my_services:'
    });
    expect(buttonToJson({ text: 'T', action: 'link', url: 'https://x' })).toEqual({
      text: 'T',
      url: 'https://x'
    });
  });

  test('rowsToKeyboard drops empty rows and returns null when nothing is left', () => {
    expect(rowsToKeyboard([[], []])).toBeNull();
    expect(rowsToKeyboard([[{ text: 'M', action: 'main_menu' }], []])).toEqual([
      [{ text: 'M', callback_data: 'main_menu:' }]
    ]);
  });

  test('keyboardToRows is the inverse of rowsToKeyboard', () => {
    const rows = [
      [{ text: 'a', action: 'buy_menu' }],
      [
        { text: 'b', action: 'buy_service', serviceId: 3 },
        { text: 'c', action: 'link', url: 'https://x' }
      ]
    ];
    expect(keyboardToRows(rowsToKeyboard(rows))).toEqual(rows);
  });

  test('unknown callbacks come back as a link with a warning flag', () => {
    expect(keyboardToRows([[{ text: 'x', callback_data: 'foo' }]])).toEqual([
      [{ text: 'x', action: 'link', url: '', unknown: true }]
    ]);
  });

  test('canAddButton is false at 8 per row', () => {
    expect(MAX_PER_ROW).toBe(8);
    const full = [Array.from({ length: 8 }, () => ({ text: 'x', action: 'main_menu' }))];
    expect(canAddButton(full, 0)).toBe(false);
    const seven = [Array.from({ length: 7 }, () => ({ text: 'x', action: 'main_menu' }))];
    expect(canAddButton(seven, 0)).toBe(true);
  });

  test('canAddButton and canAddRow are false at 100 buttons in total', () => {
    expect(MAX_BUTTONS).toBe(100);
    const hundred = Array.from({ length: 100 }, () => [{ text: 'x', action: 'main_menu' }]);
    expect(canAddRow(hundred)).toBe(false);
    expect(canAddButton(hundred, 0)).toBe(false);
    expect(canAddRow(hundred.slice(0, 99))).toBe(true);
  });
});

describe('button validation', () => {
  test('accepts a complete button', () => {
    expect(buttonError({ text: 'Buy', action: 'buy_menu' })).toBeNull();
    expect(buttonError({ text: 'Site', action: 'link', url: 'https://x.test' })).toBeNull();
  });

  test('flags empty and over-long text', () => {
    expect(buttonError({ text: '   ', action: 'main_menu' })).toMatch(/1 to 64/);
    expect(buttonError({ text: 'a'.repeat(65), action: 'main_menu' })).toMatch(/1 to 64/);
  });

  test('flags unknown actions, missing service and bad links', () => {
    expect(buttonError({ text: 'Old', action: 'link', url: '', unknown: true })).toMatch(/unknown/);
    expect(buttonError({ text: 'Buy', action: 'buy_service' })).toMatch(/service/);
    expect(buttonError({ text: 'Bad', action: 'link', url: 'javascript:alert(1)' })).toMatch(
      /Link/
    );
  });

  test('rowsError returns the first problem or null', () => {
    expect(rowsError([[{ text: 'Ok', action: 'main_menu' }]])).toBeNull();
    expect(
      rowsError([[{ text: 'Ok', action: 'main_menu' }], [{ text: '', action: 'main_menu' }]])
    ).toMatch(/1 to 64/);
  });
});

describe('use discount code button', () => {
  test('is not one of the always-available actions', () => {
    expect(ACTIONS.map((a) => a.id)).not.toContain('use_code');
  });

  test('round trips through the keyboard JSON', () => {
    const rows = [[{ text: 'Use it', action: 'use_code' }]];
    const keyboard = rowsToKeyboard(rows);
    expect(keyboard).toEqual([[{ text: 'Use it', callback_data: USE_CODE_DATA }]]);
    expect(USE_CODE_DATA).toBe('dc:use:{discount_code}');
    expect(keyboardToRows(keyboard)).toEqual(rows);
    expect(usesCode(rows)).toBe(true);
    expect(usesCode([[{ text: 'x', action: 'main_menu' }]])).toBe(false);
  });

  test('the filled callback fits Telegram: dc:use: plus a 32 character code', () => {
    expect(('dc:use:' + 'A'.repeat(32)).length).toBeLessThanOrEqual(64);
  });
});
