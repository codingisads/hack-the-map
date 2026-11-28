"""Address search through Nominatim (OpenStreetMap's geocoder).

Requests go through our server so we can respect Nominatim's usage policy
(https://operations.osmfoundation.org/policies/nominatim/): an identifying
User-Agent, at most one request per second, and caching of repeated queries.

Settings (optional, read from the environment):
- GEOCODER_USER_AGENT: identifies the app to Nominatim.
- GEOCODER_VIEWBOX: "west,north,east,south" area whose results are preferred.
"""
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from django.core.cache import cache

from entities.state import normalize_name

NOMINATIM_URL = 'https://nominatim.openstreetmap.org/search'
USER_AGENT = os.environ.get('GEOCODER_USER_AGENT', 'hack-the-map/0.1 (resource map, Django)')
VIEWBOX = os.environ.get('GEOCODER_VIEWBOX', '2.05,41.47,2.25,41.30')  # Barcelona
CACHE_SECONDS = 60 * 60 * 24
MIN_INTERVAL = 1.0  # seconds between requests (Nominatim policy)
TIMEOUT = 6

_lock = threading.Lock()
_last_request = 0.0


class GeocodingError(Exception):
    pass


def _cache_key(query, limit):
    digest = hashlib.sha1(f'{normalize_name(query)}|{limit}'.encode()).hexdigest()
    return f'geocode:{digest}'


def _fetch(params):
    global _last_request
    url = f'{NOMINATIM_URL}?{urllib.parse.urlencode(params)}'
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with _lock:
        wait = MIN_INTERVAL - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise GeocodingError(str(exc)) from exc
        finally:
            _last_request = time.monotonic()


def geocode(query, limit=5):
    """List of {label, lat, lng, type} for a free-text address or place."""
    key = _cache_key(query, limit)
    cached = cache.get(key)
    if cached is not None:
        return cached

    data = _fetch({
        'q': query,
        'format': 'jsonv2',
        'limit': limit,
        'countrycodes': 'es',
        'viewbox': VIEWBOX,
        'bounded': 0,  # prefer the viewbox, but allow results outside it
        'accept-language': 'ca,es',
    })
    results = []
    for item in data if isinstance(data, list) else []:
        try:
            results.append({
                'label': item['display_name'],
                'lat': float(item['lat']),
                'lng': float(item['lon']),
                'type': item.get('type', ''),
            })
        except (KeyError, TypeError, ValueError):
            continue
    cache.set(key, results, CACHE_SECONDS)
    return results
