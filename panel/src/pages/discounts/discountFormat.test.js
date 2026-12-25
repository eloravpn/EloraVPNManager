import dayjs from 'dayjs';
import {
  codeLink,
  coveredServices,
  discountLabel,
  emptyValues,
  generateCode,
  offerSchema,
  offerState,
  offerSummary,
  serverErrors,
  statusLabel,
  toFormValues,
  toPayload
} from './discountFormat';

const valid = (overrides = {}) => ({
  ...emptyValues(),
  name: 'Nowruz',
  code: 'NOWRUZ20',
  discount_value: 20,
  ...overrides
});

const errorsOf = async (values) => {
  try {
    await offerSchema.validate(values, { abortEarly: false });
    return {};
  } catch (error) {
    return Object.fromEntries(error.inner.map((e) => [e.path, e.message]));
  }
};

// The round-trip tests only mean something away from UTC; the machine's zone is used
// (jest cannot switch zones from inside a test file).
const localOffsetMinutes = -new Date(2026, 11, 20).getTimezoneOffset();

describe('offerSummary', () => {
  test('reads the offer back in one line', () => {
    const values = valid({
      discount_value: 20,
      max_discount: 100000,
      all_services: false,
      service_ids: [1, 2],
      first_purchase_only: true,
      ends_at: dayjs('2026-12-20T09:00:00Z'),
      max_uses: 100
    });
    expect(offerSummary(values)).toBe(
      '20% off (up to 100,000) on 2 services, first purchase only, until 1405/9/29 12:30, 100 uses'
    );
  });

  test('a fixed amount on all services, nothing else', () => {
    expect(offerSummary(valid({ discount_type: 'fixed', discount_value: 50000 }))).toBe(
      '50,000 off on all services'
    );
  });

  test('counts other conditions', () => {
    expect(offerSummary(valid({ min_balance: 1000, channel: '@news' }))).toBe(
      '20% off on all services, 2 other conditions'
    );
  });
});

describe('toPayload', () => {
  test('empty fields are null, never 0', () => {
    const payload = toPayload(valid());
    [
      'max_discount',
      'min_order_amount',
      'max_order_amount',
      'min_total_spent',
      'max_total_spent',
      'min_purchases',
      'max_purchases',
      'min_balance',
      'max_balance',
      'min_member_days',
      'max_member_days',
      'max_uses',
      'valid_days',
      'channel',
      'starts_at',
      'ends_at'
    ].forEach((field) => expect(payload[field]).toBeNull());
  });

  test('the first purchase switch sets the maximum to 0 and off leaves it empty', () => {
    expect(toPayload(valid({ first_purchase_only: true })).max_purchases).toBe(0);
    expect(toPayload(valid({ first_purchase_only: false })).max_purchases).toBeNull();
  });

  test('a typed 0 is kept', () => {
    expect(toPayload(valid({ min_balance: 0, max_purchases: 0 })).min_balance).toBe(0);
    expect(toPayload(valid({ max_purchases: 0 })).max_purchases).toBe(0);
    expect(toPayload(valid({ max_purchases: '0' })).max_purchases).toBe(0);
  });

  test('shared sends the upper-cased code, personal none', () => {
    expect(toPayload(valid({ code: ' nowruz20 ' })).code).toBe('NOWRUZ20');
    const personal = toPayload(valid({ kind: 'personal', code: 'IGNORED', valid_days: 5 }));
    expect(personal.code).toBeNull();
    expect(personal.valid_days).toBe(5);
    expect(toPayload(valid({ valid_days: 5 })).valid_days).toBeNull();
  });

  test('all services sends no list; a fixed discount no maximum', () => {
    expect(toPayload(valid({ service_ids: [3] })).service_ids).toEqual([]);
    expect(toPayload(valid({ discount_type: 'fixed', max_discount: 5 })).max_discount).toBeNull();
  });

  test('times carry an explicit offset', () => {
    const payload = toPayload(valid({ ends_at: dayjs('2026-12-20T09:00:00') }));
    expect(payload.ends_at).toMatch(/Z$/);
  });
});

describe('server time round trip', () => {
  const offer = {
    name: 'o',
    kind: 'shared',
    code: 'NOWRUZ20',
    discount_type: 'percent',
    discount_value: 20,
    max_discount: null,
    starts_at: '2026-12-15T21:30:00',
    ends_at: '2026-12-20T18:30:00',
    all_services: true,
    service_ids: [],
    max_purchases: 0,
    stacks_with_service_discount: true,
    channel: null,
    max_uses_per_user: 1
  };

  test('open and save without changes keeps both dates', () => {
    const payload = toPayload(toFormValues(offer));
    expect(payload.starts_at).toBe('2026-12-15T21:30:00.000Z');
    expect(payload.ends_at).toBe('2026-12-20T18:30:00.000Z');
  });

  test('the form shows the stored UTC time in local time', () => {
    const local = new Date(Date.UTC(2026, 11, 20, 18, 30));
    const shown = toFormValues(offer).ends_at;
    expect([shown.hour(), shown.minute()]).toEqual([local.getHours(), local.getMinutes()]);
    expect(shown.valueOf()).toBe(local.getTime());
    expect(localOffsetMinutes).toBe(-local.getTimezoneOffset());
  });

  test('first purchase only survives the trip, and null counts stay null', () => {
    const values = toFormValues({ ...offer, min_balance: null });
    expect(values.first_purchase_only).toBe(true);
    const payload = toPayload(values);
    expect(payload.max_purchases).toBe(0);
    expect(payload.min_balance).toBeNull();
  });

  test('a zero in a number field is not turned into empty', () => {
    expect(toFormValues({ ...offer, max_purchases: 3, min_balance: 0 }).min_balance).toBe(0);
  });
});

describe('offerSchema', () => {
  test('a valid offer passes', async () => {
    expect(await errorsOf(valid())).toEqual({});
  });

  test('percent 0 and 101', async () => {
    expect((await errorsOf(valid({ discount_value: 0 }))).discount_value).toBeTruthy();
    expect((await errorsOf(valid({ discount_value: 101 }))).discount_value).toBeTruthy();
    expect(await errorsOf(valid({ discount_value: 100 }))).toEqual({});
    expect(await errorsOf(valid({ discount_type: 'fixed', discount_value: 500000 }))).toEqual({});
  });

  test('end before start', async () => {
    const errors = await errorsOf(
      valid({ starts_at: dayjs('2026-12-20T10:00:00'), ends_at: dayjs('2026-12-19T10:00:00') })
    );
    expect(errors.ends_at).toBeTruthy();
  });

  test('maximum below minimum', async () => {
    const errors = await errorsOf(valid({ min_order_amount: 500, max_order_amount: 100 }));
    expect(errors.max_order_amount).toBeTruthy();
    expect(await errorsOf(valid({ min_order_amount: 500, max_order_amount: 500 }))).toEqual({});
  });

  test('no service chosen', async () => {
    expect(
      (await errorsOf(valid({ all_services: false, service_ids: [] }))).service_ids
    ).toBeTruthy();
    expect(await errorsOf(valid({ all_services: false, service_ids: [1] }))).toEqual({});
  });

  test('a shared offer needs a good code, a personal one none', async () => {
    expect((await errorsOf(valid({ code: '' }))).code).toBeTruthy();
    expect((await errorsOf(valid({ code: 'ab' }))).code).toBeTruthy();
    expect(await errorsOf(valid({ kind: 'personal', code: '' }))).toEqual({});
  });

  test('0 is allowed where it means something', async () => {
    expect(await errorsOf(valid({ max_purchases: 0 }))).toEqual({});
  });

  test('channel format', async () => {
    expect((await errorsOf(valid({ channel: 'x y' }))).channel).toBeTruthy();
    expect(await errorsOf(valid({ channel: 'https://t.me/mychannel' }))).toEqual({});
    expect(await errorsOf(valid({ channel: '@mychannel' }))).toEqual({});
  });
});

describe('list labels', () => {
  const now = dayjs('2026-12-15T12:00:00Z');
  const offer = (fields) => ({
    active: true,
    starts_at: null,
    ends_at: null,
    max_uses: null,
    used_count: 0,
    ...fields
  });

  test('discountLabel', () => {
    expect(
      discountLabel({ discount_type: 'percent', discount_value: 20, max_discount: 100000 })
    ).toBe('20%, max 100k');
    expect(discountLabel({ discount_type: 'fixed', discount_value: 50000 })).toBe('50,000');
    expect(
      discountLabel({ discount_type: 'percent', discount_value: 15, max_discount: null })
    ).toBe('15%');
  });

  test('states follow the server order', () => {
    expect(offerState(offer({ active: false }), now)).toBe('paused');
    expect(offerState(offer({ ends_at: '2026-12-15T12:00:00' }), now)).toBe('ended');
    expect(offerState(offer({ max_uses: 5, used_count: 5 }), now)).toBe('used_up');
    expect(offerState(offer({ starts_at: '2026-12-16T00:00:00' }), now)).toBe('scheduled');
    expect(offerState(offer(), now)).toBe('active');
  });

  test('labels', () => {
    expect(statusLabel(offer({ ends_at: '2026-12-18T11:00:00' }), now)).toBe('Ends in 3 days');
    expect(statusLabel(offer({ ends_at: '2027-03-01T00:00:00' }), now)).toBe('Active');
    expect(statusLabel(offer({ max_uses: 1, used_count: 1 }), now)).toBe('Used up');
  });
});

describe('codes', () => {
  test('link', () => {
    expect(codeLink('elora_bot', 'A_B1')).toBe('https://t.me/elora_bot?start=c_A_B1');
  });

  test('generated codes use the safe alphabet', () => {
    if (!globalThis.crypto?.getRandomValues) {
      // jsdom has no WebCrypto
      globalThis.crypto = require('crypto').webcrypto;
    }
    for (let i = 0; i < 50; i += 1) {
      expect(generateCode()).toMatch(/^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{8}$/);
    }
  });
});

describe('serverErrors', () => {
  const response = (status, detail) => ({ response: { status, data: { detail } } });

  test('422 goes to its field, root errors become the message', () => {
    expect(
      serverErrors(
        response(422, [
          { loc: ['body', 'discount_value'], msg: 'bad' },
          { loc: ['body', '__root__'], msg: 'ends_at must be after starts_at' }
        ])
      )
    ).toEqual({
      fields: { discount_value: 'bad' },
      message: 'ends_at must be after starts_at'
    });
  });

  test('409 is the code, 400 a message', () => {
    expect(
      serverErrors(response(409, 'This code is already used by another offer.')).fields.code
    ).toBe('This code is already used by another offer.');
    expect(serverErrors(response(400, 'Add the bot as an admin of @x first')).message).toBe(
      'Add the bot as an admin of @x first'
    );
  });
});

describe('coveredServices', () => {
  const services = [
    { id: 1, name: 'Free test', price: 0, discount: 0 },
    { id: 2, name: 'Cheap after discount', price: 100000, discount: 60000 },
    { id: 3, name: 'Dear', price: 500000, discount: 0 },
    { id: 4, name: 'Fully discounted', price: 50000, discount: 80000 }
  ];

  test('skips free services, counts the own discount, ignores the rest', () => {
    expect(coveredServices(50000, services).map((s) => s.id)).toEqual([2]);
    expect(coveredServices(39000, services)).toEqual([]);
    expect(coveredServices(500000, services).map((s) => s.id)).toEqual([2, 3]);
    expect(coveredServices(0, services)).toEqual([]);
  });
});
