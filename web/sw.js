// web/sw.js
// Cache-first for all game assets; network-first for external APIs.
// Bump CACHE_VERSION when deploying a new wordlist or JS update.

const CACHE_VERSION = 'wordiculum-v1';

const PRECACHE = [
  './',
  './index.html',
  './style.css',
  './manifest.json',
  './js/trie.js',
  './js/game.js',
  './js/scoring.js',
  './js/storage.js',
  './js/wordlist.js',
  './js/definitions.js',
  './js/leaderboard.js',
  './js/ui.js',
  './js/app.js',
  './wordlist.txt',
  './icon-192.png',
  './icon-512.png',
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_VERSION).then(cache => cache.addAll(PRECACHE))
  );
  self.skipWaiting();
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(
        keys.filter(k => k !== CACHE_VERSION).map(k => caches.delete(k))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);

  // Network-first for external APIs (leaderboard + definitions)
  if (url.hostname !== self.location.hostname) {
    event.respondWith(
      fetch(event.request).catch(() => new Response('', { status: 503 }))
    );
    return;
  }

  // Cache-first for all local game assets
  event.respondWith(
    caches.match(event.request).then(cached => {
      if (cached) return cached;
      return fetch(event.request).then(response => {
        const clone = response.clone();
        caches.open(CACHE_VERSION).then(cache => cache.put(event.request, clone));
        return response;
      });
    })
  );
});
