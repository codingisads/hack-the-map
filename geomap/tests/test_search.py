import io
import json
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from entities.models import Access
from geomap import geocoding

from .test_api import make_entity

PLACA_CATALUNYA = (41.3870, 2.1700)


class NearbyApiTests(TestCase):
    url = reverse('geomap:api_entity_nearby')

    def get(self, lat=PLACA_CATALUNYA[0], lng=PLACA_CATALUNYA[1], **params):
        return self.client.get(self.url, {'lat': lat, 'lng': lng, **params})

    def test_requires_valid_point(self):
        self.assertEqual(self.client.get(self.url).status_code, 400)
        self.assertEqual(self.client.get(self.url, {'lat': 'x', 'lng': 2}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {'lat': 95, 'lng': 2}).status_code, 400)

    def test_sorted_by_distance_with_distance(self):
        far = make_entity('Far', lat=41.4000, lng=2.1700)    # ~1.4 km
        near = make_entity('Near', lat=41.3880, lng=2.1700)  # ~110 m
        mid = make_entity('Mid', lat=41.3920, lng=2.1700)    # ~560 m
        results = self.get().json()['results']

        self.assertEqual([r['id'] for r in results], [near.id, mid.id, far.id])
        self.assertAlmostEqual(results[0]['distance_m'], 111, delta=5)

    def test_expands_radius_until_enough_results(self):
        make_entity('Sabadell', lat=41.5463, lng=2.1086)  # ~18 km away
        data = self.get(limit=1).json()
        self.assertEqual([r['name'] for r in data['results']], ['Sabadell'])
        self.assertGreater(data['radius_m'], 10_000)

    def test_radius_returns_everything_inside_the_circle(self):
        near = make_entity('Near', lat=41.3880, lng=2.1700)    # ~110 m
        mid = make_entity('Mid', lat=41.3920, lng=2.1700)      # ~560 m
        make_entity('Far', lat=41.4000, lng=2.1700)            # ~1.4 km
        data = self.get(radius=1000).json()

        self.assertEqual([r['id'] for r in data['results']], [near.id, mid.id])
        self.assertEqual(data['radius_m'], 1000)
        self.assertEqual(data['total'], 2)
        self.assertFalse(data['truncated'])

    def test_radius_with_no_results_does_not_expand(self):
        make_entity('Far', lat=41.4000, lng=2.1700)  # ~1.4 km
        data = self.get(radius=500).json()
        self.assertEqual(data['results'], [])
        self.assertEqual(data['radius_m'], 500)

    def test_radius_truncates_to_limit(self):
        for i in range(5):
            make_entity(f'E{i}', lat=41.3871 + i * 0.0005, lng=2.1700)
        data = self.get(radius=1000, limit=3).json()
        self.assertEqual(len(data['results']), 3)
        self.assertEqual(data['total'], 5)
        self.assertTrue(data['truncated'])

    def test_radius_is_validated(self):
        for radius in ('abc', '50', '20000'):
            self.assertEqual(self.get(radius=radius).status_code, 400, radius)

    def test_limit_and_service_filter(self):
        food = make_entity('Food', lat=41.3875, lng=2.1700, services=[('food', Access.DIRECT)])
        make_entity('Sleep', lat=41.3871, lng=2.1700, services=[('sleep', Access.DIRECT)])
        make_entity('Other', lat=41.3880, lng=2.1700)

        self.assertEqual(len(self.get(limit=2).json()['results']), 2)
        results = self.get(services='food').json()['results']
        self.assertEqual([r['id'] for r in results], [food.id])
        self.assertEqual(results[0]['services'], ['food'])

    def test_excludes_hidden_entities_and_contact_data(self):
        make_entity('Deleted', lat=41.3871, lng=2.1700, is_deleted=True)
        visible = make_entity('Visible', lat=41.3880, lng=2.1700)
        response = self.get()
        self.assertEqual([r['id'] for r in response.json()['results']], [visible.id])
        self.assertNotIn('secret', response.content.decode().lower())


def nominatim_response(items):
    response = io.BytesIO(json.dumps(items).encode())
    response.__enter__ = lambda self=response: self
    response.__exit__ = lambda *args: False
    return response


PLACES = [{'display_name': 'Plaça de Catalunya, Barcelona', 'lat': '41.387', 'lon': '2.170', 'type': 'square'}]


class SearchApiTests(TestCase):
    url = reverse('geomap:api_search')

    def setUp(self):
        cache.clear()
        patcher = mock.patch.object(geocoding.urllib.request, 'urlopen')
        self.urlopen = patcher.start()
        self.addCleanup(patcher.stop)
        self.urlopen.side_effect = lambda *a, **k: nominatim_response(PLACES)
        sleep = mock.patch.object(geocoding.time, 'sleep')  # don't wait for the rate limit
        sleep.start()
        self.addCleanup(sleep.stop)

    def test_query_length_is_validated(self):
        self.assertEqual(self.client.get(self.url, {'q': 'a'}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {'q': 'x' * 201}).status_code, 400)

    def test_matches_entity_names_ignoring_case_and_accents(self):
        entity = make_entity('Menjador Social Paral·lel', services=[('food', Access.DIRECT)])
        data = self.client.get(self.url, {'q': 'PARAL·LEL'}).json()

        self.assertEqual([e['id'] for e in data['entities']], [entity.id])
        self.assertEqual(data['entities'][0]['services'], ['food'])

    def test_geocodes_places(self):
        data = self.client.get(self.url, {'q': 'Plaça Catalunya'}).json()
        self.assertEqual(data['places'], [
            {'label': 'Plaça de Catalunya, Barcelona', 'lat': 41.387, 'lng': 2.17, 'type': 'square'},
        ])
        self.assertFalse(data['geocoder_error'])
        request = self.urlopen.call_args.args[0]
        self.assertIn('countrycodes=es', request.full_url)
        self.assertTrue(request.get_header('User-agent'))

    def test_geocoder_results_are_cached(self):
        self.client.get(self.url, {'q': 'Plaça Catalunya'})
        self.client.get(self.url, {'q': 'plaça  catalunya'})
        self.assertEqual(self.urlopen.call_count, 1)

    def test_geocoder_failure_is_reported_not_fatal(self):
        self.urlopen.side_effect = geocoding.urllib.error.URLError('down')
        entity = make_entity('Plaça Hostal')
        response = self.client.get(self.url, {'q': 'plaça'})

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['geocoder_error'])
        self.assertEqual(data['places'], [])
        self.assertEqual([e['id'] for e in data['entities']], [entity.id])

    def test_short_queries_skip_the_geocoder(self):
        self.client.get(self.url, {'q': 'ab'})
        self.urlopen.assert_not_called()
