from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from entities.models import Entity, EntityEvent, Service


class BackofficeEntityViewsTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='staff', password='test-pass-123'
        )
        self.entity = Entity.objects.create(
            name='Entitat de prova',
            normalized_name='entitat de prova',
            address='Carrer Major, 1',
        )
        self.service = Service.objects.create(
            entity=self.entity,
            category='food',
            schedule='De dilluns a divendres',
        )

    def test_entity_list_requires_login(self):
        response = self.client.get(reverse('backoffice:entity_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response['Location'])

    def test_entity_list_shows_entities_and_links_to_edit(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('backoffice:entity_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Entitat de prova')
        self.assertContains(
            response, reverse('backoffice:entity_edit', args=[self.entity.pk])
        )

    def test_edit_page_loads(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse('backoffice:entity_edit', args=[self.entity.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Dirección')
        self.assertContains(response, 'Horario')

    def test_entity_list_hides_inactive_entities(self):
        self.client.force_login(self.user)
        self.entity.soft_delete()

        response = self.client.get(reverse('backoffice:entity_list'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Entitat de prova')

    def test_edit_saves_entity_and_service_schedule(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('backoffice:entity_edit', args=[self.entity.pk]),
            {
                'name': 'Entitat actualitzada',
                'address': 'Carrer Nou, 2',
                'services-TOTAL_FORMS': '1',
                'services-INITIAL_FORMS': '1',
                'services-MIN_NUM_FORMS': '0',
                'services-MAX_NUM_FORMS': '1000',
                'services-0-id': str(self.service.pk),
                'services-0-entity': str(self.entity.pk),
                'services-0-schedule': 'De dilluns a dissabte',
            },
        )

        self.assertRedirects(
            response, reverse('backoffice:entity_edit', args=[self.entity.pk])
        )
        self.entity.refresh_from_db()
        self.service.refresh_from_db()
        self.assertEqual(self.entity.name, 'Entitat actualitzada')
        self.assertEqual(self.entity.address, 'Carrer Nou, 2')
        self.assertEqual(self.service.schedule, 'De dilluns a dissabte')
        event = self.entity.events.get()
        self.assertEqual(event.action, EntityEvent.Action.UPDATED)
        self.assertEqual(event.source, EntityEvent.Source.MANUAL)
        self.assertEqual(event.user, self.user)
