const CACHE_NAME = 'bf-project-auth-v3';
const ASSETS = [
  '/index.html',
  '/assets/js/auth-client.js',
  '/assets/js/access.js',
  '/assets/js/private-files.js',
  '/assets/js/execution-tax.js',
  'https://unpkg.com/react@18/umd/react.development.js',
  'https://unpkg.com/react-dom@18/umd/react-dom.development.js',
  'https://unpkg.com/@babel/standalone/babel.min.js',
  'https://cdn.jsdelivr.net/npm/chart.js',
  'https://cdn.jsdelivr.net/npm/dompurify@3/dist/purify.min.js'
];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE_NAME).then(c => c.addAll(ASSETS)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || e.request.headers.has('Authorization') || url.pathname.startsWith('/api/')) return;
  // Only the explicitly listed static app shell can enter the offline cache.
  const relative = url.origin === self.location.origin ? url.pathname : e.request.url;
  if (!ASSETS.includes(relative)) return;
  e.respondWith(fetch(e.request).then(r => { if (r.ok) { const c = r.clone(); caches.open(CACHE_NAME).then(cache => cache.put(e.request, c)); } return r; }).catch(() => caches.match(e.request)));
});
