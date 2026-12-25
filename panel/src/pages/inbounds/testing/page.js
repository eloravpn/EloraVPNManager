/* eslint-env jest */
import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import HttpService from 'components/httpService';
import Inbounds from '..';
import { OWNER } from 'testUtils';
import { host } from './data';

beforeAll(() => {
  window.appConfig = { BASE_PREFIX: 'elora' };
  window.IntersectionObserver = class {
    observe() {}
    disconnect() {}
  };
});
afterEach(() => {
  delete window.matchMedia;
});

/** A small server: `inbounds` is what it holds now. */
export const serve = (inbounds, hosts = [host]) => {
  const server = { inbounds };
  const lists = {
    hosts: () => ({ hosts, total: hosts.length }),
    'host-zones': () => ({ host_zones: [], total: 0 }),
    inbounds: ({ offset = 0, limit } = {}) => ({
      inbounds: server.inbounds.slice(offset, limit && offset + limit),
      total: server.inbounds.length
    })
  };
  server.get = jest.fn((url, { params } = {}) => {
    if (url === 'admin/me') return Promise.resolve({ data: OWNER });
    const one = url.match(/^inbounds\/(\d+)$/);
    return Promise.resolve({
      data: one ? server.inbounds.find((i) => i.id === +one[1]) : lists[url](params)
    });
  });
  ['post', 'put', 'delete'].forEach((method) => {
    server[method] = jest.fn().mockResolvedValue({ data: {} });
  });
  HttpService.mockReturnValue(server);
  return server;
};

export const openPage = async (inbounds) => {
  const server = serve(inbounds);
  const { unmount } = render(
    <MemoryRouter>
      <Inbounds />
    </MemoryRouter>
  );
  await screen.findByText(inbounds[0].remark);
  return Object.assign(server, { unmount });
};

// searches by role are slow, so only in the dialog on top when there is one
const top = () => within([...document.querySelectorAll('[role="dialog"]')].pop() ?? document.body);
export const click = (name, box = top()) => userEvent.click(box.getByRole('button', { name }));
export const action = async (id, name) => {
  await click(`Actions for #${id}`);
  await userEvent.click(within(await screen.findByRole('menu')).getByRole('menuitem', { name }));
};
// the last one: the page has a filter with the name of a form field
export const field = (name) =>
  [...document.querySelectorAll(`input[name="${name}"]`)].pop() ?? null;
// in one step: each key would draw the whole form again
export const fill = (name, value) => {
  expect(field(name)).toBeEnabled();
  fireEvent.change(field(name), { target: { value } });
};
export const choose = async (name, option) => {
  await userEvent.click(field(name).parentElement.querySelector('[role]'));
  const list = within(await screen.findByRole('listbox'));
  await userEvent.click(list.getByRole('option', { name: option }));
};
// a dialog is hidden from roles until the one above it has closed
export const reachable = (name, dialog) =>
  within(dialog).findByRole('button', { name }, { timeout: 5000 });
export const openLinks = async (id = 3) => {
  await action(id, 'Links');
  return screen.findByRole('dialog');
};
