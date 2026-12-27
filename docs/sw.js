const CACHE_NAME = 'afyonhava-v27';
const ASSETS = [
  './',
  './index.html',
  './manifest.json',
  './solar.js',
  './weather_scene.js',
  './forecast_now.js',
  './agri.js'
];

const NETWORK_ONLY_HOSTS = [
  'www.mgm.gov.tr',
  'mgm.gov.tr',
  'embed.windy.com',
  'www.windy.com'
];

function isNetworkOnly(url) {
  if (!url) return false;
  if (url.includes('weather_data.json') || url.includes('api.github.com') || url.includes('raw.githubusercontent.com')) {
    return true;
  }
  if (url.includes('FTPDATA/uzal/radar') || url.includes('/radar/')) {
    return true;
  }
  return NETWORK_ONLY_HOSTS.some(host => url.includes(host));
}

self.addEventListener('install', event => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache => cache.addAll(ASSETS)).catch(() => {})
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const url = event.request.url || '';
  if (isNetworkOnly(url)) {
    event.respondWith(fetch(event.request, { cache: 'no-store' }));
    return;
  }
  event.respondWith(
    fetch(event.request, { cache: 'no-store' }).catch(() => caches.match(event.request))
  );
});
