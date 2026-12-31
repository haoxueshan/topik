'use strict';
// Bound at render time. A stale tab must never save as a different user.
const topikPlatform = (() => {
  const { owner = '', prefix = '' } = document.documentElement.dataset;
  const scoped = key => owner ? 'topik.' + owner + '.' + key.replace(/^topik\./,'') : key;
  function request(path, options = {}) {
    const headers = new Headers(options.headers);
    if (owner) headers.set('X-Page-Owner', owner);
    return fetch(prefix + path, { ...options, headers });
  }
  return Object.freeze({ scoped, prefix, request, connected: Boolean(owner) });
})();
