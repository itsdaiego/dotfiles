const { test } = require('node:test');
const assert = require('node:assert/strict');
const { install } = require('../../.pi/agent/skills/pi-cli/scripts/dns-recovery.cjs');

function fixture(nativeError, addresses = ['192.0.2.1']) {
  const calls = [];
  const dns = { lookup(host, opts, cb) { cb(nativeError, '127.0.0.1', 4); } };
  const resolver = { resolve4(host, cb) { calls.push(host); cb(null, addresses); }, resolve6(host, cb) { calls.push(host); cb(null, ['2001:db8::1']); } };
  install(dns, resolver);
  return { dns, calls };
}
const lookup = (dns, host, opts = {}) => new Promise(resolve => dns.lookup(host, opts, (...args) => resolve(args)));
test('native success never uses fallback', async () => {
  const { dns, calls } = fixture(null);
  assert.deepEqual(await lookup(dns, 'chatgpt.com'), [null, '127.0.0.1', 4]);
  assert.deepEqual(calls, []);
});
test('ENOTFOUND on supported public domains uses fallback and honors all', async () => {
  const { dns } = fixture({ code: 'ENOTFOUND' });
  assert.deepEqual(await lookup(dns, 'chatgpt.com', { all: true }), [null, [{ address: '192.0.2.1', family: 4 }]]);
});
test('internal domains and lookalike suffixes do not reach public DNS', async () => {
  const error = { code: 'ENOTFOUND' };
  const { dns, calls } = fixture(error);
  for (const host of ['db.internal', 'fakechatgpt.com', 'chatgpt.com.attacker.test']) {
    assert.equal((await lookup(dns, host))[0], error);
  }
  assert.deepEqual(calls, []);
});
test('non-DNS failures are not masked', async () => {
  const error = { code: 'EACCES' };
  const { dns, calls } = fixture(error);
  assert.equal((await lookup(dns, 'slack.com'))[0], error);
  assert.deepEqual(calls, []);
});
test('callback-only and IPv6 lookup signatures work', async () => {
  const { dns } = fixture({ code: 'EAI_AGAIN' });
  assert.deepEqual(await new Promise(r => dns.lookup('api.slack.com', (...args) => r(args))), [null, '192.0.2.1', 4]);
  assert.deepEqual(await lookup(dns, 'gitlab.com', 6), [null, '2001:db8::1', 6]);
});
test('string IPv6 family is honored', async () => {
  const { dns } = fixture({ code: 'ENOTFOUND' });
  assert.deepEqual(await lookup(dns, 'api.slack.com', { family: 'IPv6', all: true }),
    [null, [{ address: '2001:db8::1', family: 6 }]]);
});
test('empty fallback preserves original error', async () => {
  const error = { code: 'ENOTFOUND' };
  const { dns } = fixture(error, []);
  assert.equal((await lookup(dns, 'slack.com'))[0], error);
});
