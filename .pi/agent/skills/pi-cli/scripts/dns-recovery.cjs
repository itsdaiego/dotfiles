'use strict';

// Keep public resolver fallback limited to the integration/provider domains.
// Internal names must never be sent to a public resolver.
const domains = ['chatgpt.com', 'openai.com', 'slack.com', 'gitlab.com'];
function install(dns, resolver) {
  const nativeLookup = dns.lookup.bind(dns);
  dns.lookup = function (hostname, options, callback) {
    if (typeof options === 'function') {
      callback = options;
      options = {};
    }
    const opts = typeof options === 'number' ? { family: options } : (options || {});
    return nativeLookup(hostname, options, (error, address, family) => {
      const supported = typeof hostname === 'string' && domains.some(domain =>
        hostname === domain || hostname.endsWith('.' + domain));
      if (!error || !['ENOTFOUND', 'EAI_AGAIN'].includes(error.code) || !supported) {
        return callback(error, address, family);
      }
      const resolvedFamily = opts.family === 6 || opts.family === 'IPv6' ? 6 : 4;
      resolver[resolvedFamily === 6 ? 'resolve6' : 'resolve4'](hostname, (resolveError, addresses) => {
        if (resolveError || !addresses?.length) return callback(error);
        if (opts.all) return callback(null, addresses.map(address => ({ address, family: resolvedFamily })));
        callback(null, addresses[0], resolvedFamily);
      });
    });
  };
}

module.exports = { install };
if (process.env.PI_CLI_DNS_RECOVERY === '1') {
  const dns = require('node:dns');
  const resolver = new dns.Resolver({ timeout: 2000, tries: 1 });
  resolver.setServers((process.env.PI_CLI_DNS_FALLBACK_SERVERS || '1.1.1.1,1.0.0.1').split(','));
  install(dns, resolver);
}
