from django.test import TestCase
from django.urls import reverse

from entities.models import Access, Entity, Service
from entities.state import normalize_name
from geomap import api

BCN_BBOX = '2.05,41.30,2.25,41.47'


def make_entity(name, lat=41.38, lng=2.17, services=(), **fields):
    entity = Entity.objects.create(
        name=name, normalized_name=normalize_name(name), latitude=lat, longitude=lng,
        contact_person='Secret Person', contact_email='secret@example.org', **fields,
    )
    for category, access in services:
        Service.objects.create(entity=entity, category=category, access=access, schedule='9-14')
    return entity


class EntityListApiTests(TestCase):
    url = reverse('geomap:api_entity_list')

    def get(self, **params):
        return self.client.get(self.url, params)

    def ids(self, response):
        return {f['id'] for f in response.json()['features']}

    def test_bbox_is_required(self):
        self.assertEqual(self.get().status_code, 400)
        self.assertEqual(self.get(bbox='1,2,3').status_code, 400)
        self.assertEqual(self.get(bbox='2,41,1,42').status_code, 400)  # west > east

    def test_returns_only_entities_inside_bbox(self):
        inside = make_entity('Inside')
        make_entity('Girona', lat=41.98, lng=2.82)
        response = self.get(bbox=BCN_BBOX)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ids(response), {inside.id})
        feature = response.json()['features'][0]
        self.assertEqual(feature['geometry']['coordinates'], [2.17, 41.38])

    def test_excludes_deleted_merged_and_unlocated(self):
        visible = make_entity('Visible')
        make_entity('Deleted', is_deleted=True)
        make_entity('Merged', merged_into=visible)
        make_entity('No location', lat=None, lng=None)

        self.assertEqual(self.ids(self.get(bbox=BCN_BBOX)), {visible.id})

    def test_lists_available_services_only(self):
        make_entity('A', services=[('food', Access.DIRECT), ('sleep', Access.NO), ('rest', Access.REFERRAL)])
        props = self.get(bbox=BCN_BBOX).json()['features'][0]['properties']
        self.assertEqual(props['services'], ['food', 'rest'])

    def test_service_filter(self):
        food = make_entity('Food', services=[('food', Access.DIRECT), ('hygiene', Access.DIRECT)])
        make_entity('No food', services=[('food', Access.NO)])
        sleep = make_entity('Sleep', services=[('sleep', Access.REFERRAL)])

        self.assertEqual(self.ids(self.get(bbox=BCN_BBOX, services='food')), {food.id})
        self.assertEqual(self.ids(self.get(bbox=BCN_BBOX, services='food,sleep')), {food.id, sleep.id})
        self.assertEqual(self.get(bbox=BCN_BBOX, services='food,unknown').status_code, 400)

    def test_limit_and_truncated_flag(self):
        for i in range(5):
            make_entity(f'E{i}')
        data = self.get(bbox=BCN_BBOX, limit=3).json()
        self.assertEqual(len(data['features']), 3)
        self.assertTrue(data['truncated'])

        data = self.get(bbox=BCN_BBOX, limit=10).json()
        self.assertFalse(data['truncated'])

    def test_limit_is_capped(self):
        self.assertEqual(self.get(bbox=BCN_BBOX, limit=10_000).json()['limit'], api.MAX_LIMIT)

    def test_constant_number_of_queries(self):
        for i in range(20):
            make_entity(f'E{i}', services=[('food', Access.DIRECT), ('rest', Access.YES)])
        with self.assertNumQueries(2):  # entities + their services, regardless of count
            self.get(bbox=BCN_BBOX)

    def test_no_internal_data_in_list(self):
        make_entity('A')
        self.assertNotIn('secret', self.get(bbox=BCN_BBOX).content.decode())


class EntityDetailApiTests(TestCase):
    def url(self, entity):
        return reverse('geomap:api_entity_detail', args=[entity.pk])

    def test_returns_public_card_with_available_services(self):
        entity = make_entity('A', address='Carrer Major 1',
                             services=[('food', Access.DIRECT), ('sleep', Access.NO)])
        data = self.client.get(self.url(entity)).json()

        self.assertEqual(data['name'], 'A')
        self.assertEqual(data['address'], 'Carrer Major 1')
        self.assertEqual([s['category'] for s in data['services']], ['food'])
        self.assertEqual(data['services'][0]['schedule'], '9-14')

    def test_access_labels_are_short(self):
        entity = make_entity('A', services=[
            ('food', Access.DIRECT), ('sleep', Access.REFERRAL), ('rest', Access.YES),
        ])
        labels = {s['category']: s['access_label'] for s in self.client.get(self.url(entity)).json()['services']}
        self.assertEqual(labels, {
            'food': 'Acceso directo',
            'sleep': 'Requiere derivación',
            'rest': 'Disponible',
        })

    def test_does_not_expose_contact_data(self):
        entity = make_entity('A')
        content = self.client.get(self.url(entity)).content.decode()
        self.assertNotIn('secret', content.lower())
        self.assertNotIn('contact', content)

    def test_hidden_entities_are_404(self):
        for entity in (make_entity('Deleted', is_deleted=True), make_entity('No loc', lat=None, lng=None)):
            self.assertEqual(self.client.get(self.url(entity)).status_code, 404)


class MapPageTests(TestCase):
    def test_map_page_is_public(self):
        response = self.client.get(reverse('geomap:map'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="map"')

    def test_map_page_has_logo_search_and_disabled_radius(self):
        response = self.client.get(reverse('geomap:map'))
        self.assertContains(response, 'img/arrels-logo.png')
        self.assertContains(response, 'role="search"')
        self.assertContains(response, 'id="locate-btn"')
        # The radius slider starts disabled (no location chosen yet) and
        # moves between the configured anchor points.
        self.assertContains(response, 'id="radius-range"')
        self.assertRegex(response.content.decode(), r'id="radius-range"[^>]*\bdisabled\b')
        self.assertEqual(response.context['radius_values'], [250, 500, 1000, 1500, 2000])
        self.assertContains(response, 'id="radius-stops-data"')
