export const host = {
  id: 1,
  name: 'Germany',
  enable: true,
  last_contact_at: '2026-12-24T10:00:00',
  last_error: null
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
  created_at: '2026-12-01T10:00:00',
  modified_at: '2026-12-01T10:00:00'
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
  missing_since: null,
  other_protocol: null,
  links: [link],
  created_at: '2026-12-01T10:00:00',
  modified_at: '2026-12-01T10:00:00'
};
export const second = { ...inbound, id: 4, remark: 'Second', key: 8, links: [] };
