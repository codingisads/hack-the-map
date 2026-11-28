from django.test import TestCase
from django.urls import reverse

from entities.models import Entity, Service


class PrintablePagesTests(TestCase):
    def make_entity(self, **fields):
        return Entity.objects.create(
            name='Centro de prueba',
            normalized_name='centro de prueba',
            latitude=41.38,
            longitude=2.17,
            **fields,
        )

    def test_selection_pdf_is_public_and_contains_only_public_essentials(self):
        entity = self.make_entity(address='Carrer Major 1')
        Service.objects.create(
            entity=entity,
            category='food',
            access='direct',
            schedule='De lunes a viernes, de 9 a 14 h',
            appointment='No hace falta cita',
            details={'description': 'Texto interno de descripción extensa'},
        )

        response = self.client.get(
            reverse('geomap:print_selection'),
            {'bbox': '2.16,41.37,2.18,41.39'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'<html lang="es">', response.content)
        self.assertContains(response, 'Carrer Major 1')
        self.assertContains(response, 'De lunes a viernes, de 9 a 14 h')
        self.assertNotContains(response, 'No hace falta cita')
        self.assertNotContains(response, 'Texto interno de descripción extensa')

    def test_poster_pdf_is_public(self):
        entity = self.make_entity(in_printed_guide=True)
        Service.objects.create(
            entity=entity,
            category='food',
            access='direct',
            schedule='De 9 a 14 h',
        )

        response = self.client.get(reverse('geomap:print_poster'))

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'<html lang="es">', response.content)
        self.assertContains(response, 'Centro de prueba')

    def test_poster_only_lists_entities_marked_for_the_printed_guide(self):
        marked = self.make_entity(in_printed_guide=True)
        hidden = Entity.objects.create(
            name='Centro sin marcar', normalized_name='centro sin marcar',
            latitude=41.39, longitude=2.16,
        )
        for entity in (marked, hidden):
            Service.objects.create(entity=entity, category='sleep', access='direct')

        response = self.client.get(reverse('geomap:print_poster'))

        self.assertContains(response, 'Centro de prueba')
        self.assertNotContains(response, 'Centro sin marcar')
        self.assertEqual(response.context['marked_count'], 1)
        self.assertEqual(len(response.context['print_config']['markers']), 1)

    def test_poster_without_marked_entities_tells_how_to_mark_them(self):
        response = self.client.get(reverse('geomap:print_poster'))

        self.assertContains(response, 'Todavía no hay ninguna entidad marcada')
        self.assertEqual(response.context['print_config']['markers'], [])

    def test_poster_leaves_out_needs_not_in_the_guide_and_renumbers(self):
        only_advice = self.make_entity(in_printed_guide=True, postal_code='08001')
        Service.objects.create(entity=only_advice, category='advice', access='direct')
        food = Entity.objects.create(
            name='Comedor', normalized_name='comedor', postal_code='08002',
            latitude=41.38, longitude=2.17, in_printed_guide=True,
        )
        Service.objects.create(entity=food, category='food', access='referral', schedule='De 13 a 15 h')
        Service.objects.create(entity=food, category='employment', access='direct')

        response = self.client.get(reverse('geomap:print_poster'))

        sections = response.context['sections']
        self.assertEqual([s['category'] for s in sections], ['food'])
        card = sections[0]['entries'][0]['card']
        self.assertEqual((card['name'], card['number']), ('Comedor', 1))
        self.assertTrue(sections[0]['entries'][0]['service']['needs_referral'])
        self.assertNotContains(response, 'Centro de prueba')

    def test_selection_by_radius_is_sorted_by_distance_and_filtered(self):
        near = self.make_entity()
        far = Entity.objects.create(
            name='Centro lejano', normalized_name='centro lejano', latitude=41.384, longitude=2.17,
        )
        other = Entity.objects.create(
            name='Solo higiene', normalized_name='solo higiene', latitude=41.3801, longitude=2.17,
        )
        for entity in (near, far):
            Service.objects.create(entity=entity, category='food', access='direct')
        Service.objects.create(entity=other, category='hygiene', access='direct')

        response = self.client.get(reverse('geomap:print_selection'), {
            'lat': '41.38', 'lng': '2.17', 'radius': '1000', 'services': 'food', 'label': 'Plaça',
        })

        self.assertEqual([c['name'] for c in response.context['cards']], ['Centro de prueba', 'Centro lejano'])
        self.assertContains(response, 'Recursos a menos de 1 km de Plaça')

    def test_selection_requires_a_point_or_an_area(self):
        response = self.client.get(reverse('geomap:print_selection'))
        self.assertEqual(response.status_code, 400)
