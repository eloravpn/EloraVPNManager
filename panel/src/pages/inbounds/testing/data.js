export const host = {
  id: 1,
  name: 'Germany',
  enable: true,
  last_contact_at: '2026-12-24T10:00:00',
  last_error: null,
  inbounds_on: 1,
  accounts_off: null
};
export const texts = {
  domain: 'label',
  host: 'cdn.example.com',
  sni: 'sni.example.com',
  address: 'de.example.com',
  path: '/ws',
  pbk: '',
  sid: '',
  spx: ''
};
export const link = {
  id: 11,
  inbound_id: 3,
  remark: 'Fast',
  port: 443,
  ...texts,
  alpns: ['h2'],
  enable: true,
  develop: false,
  network: 'ws',
  finger_print: 'chrome',
  security: 'tls',
  type: 'vless',
  pinned: true,
  preview: 'vless://sample@de.example.com:443#Fast',
  problem: null,
  created_at: '2026-12-01T10:00:00',
  modified_at: '2026-12-01T10:00:00'
};
/** A link that takes every value from x-ui. */
export const following = {
  ...Object.fromEntries(Object.keys(link).map((name) => [name, null])),
  id: 21,
  inbound_id: 3,
  enable: true,
  develop: false,
  pinned: false,
  preview: 'vless://sample@x-ui.example.com:8443#Main'
};
export const linkDefaults = {
  remark: 'Main',
  address: 'x-ui.example.com',
  port: 8443,
  security: 'tls',
  network: 'ws',
  sni: 'x-ui-sni.example.com',
  host: null,
  path: '/x-ui',
  finger_print: 'chrome',
  alpns: ['h2', 'http/1.1'],
  pbk: null,
  sid: null,
  internal_only: false,
  uses_path: true
};
export const inbound = {
  id: 3,
  remark: 'Main',
  host_id: 1,
  host,
  key: 7,
  type: 'trojan',
  protocol: 'vless',
  flow: 'xtls-rprx-vision',
  enable: true,
  port: 8443,
  network: 'tcp',
  security: 'reality',
  x_ui_state: 'ok',
  off_in_x_ui: false,
  missing_since: null,
  accounts_off: null,
  other_protocol: null,
  link_defaults: linkDefaults,
  links: [link],
  created_at: '2026-12-01T10:00:00',
  modified_at: '2026-12-01T10:00:00'
};
export const second = { ...inbound, id: 4, remark: 'Second', key: 8, links: [] };
