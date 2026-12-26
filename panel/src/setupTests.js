// jest-dom adds custom jest matchers for asserting on DOM nodes.
// allows you to do things like:
// expect(element).toHaveTextContent(/react/i)
// learn more: https://github.com/testing-library/jest-dom
import '@testing-library/jest-dom';

// Tests that fill a whole form take 4 s alone; the default 5 s fails them on a busy computer.
jest.setTimeout(20000);
