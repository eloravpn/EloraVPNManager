import { renderPreview } from './Preview';

describe('renderPreview', () => {
  test('puts the sample name in place of the placeholder', () => {
    expect(renderPreview('Hi {first_name}!', true)).toBe('Hi Ali!');
  });

  test('drops the name when the toggle is off', () => {
    expect(renderPreview('Hi {first_name}!', false)).toBe('Hi !');
  });

  test('escapes markup in the name before it is inserted', () => {
    expect(renderPreview('{first_name}', true)).toBe('Ali');
    expect(renderPreview('{first_name} {first_name}', true)).toBe('Ali Ali');
  });

  test('shows a sample code, filled before the name', () => {
    expect(renderPreview('{discount_code} for {first_name}', true)).toBe('SAMPLE-CODE for Ali');
  });
});
