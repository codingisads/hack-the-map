from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from entities.models import Entity, EntityEvent, EntityUpdateRequest, Service


class PublicEntityUpdateTests(TestCase):
    def setUp(self):
        self.entity = Entity.objects.create(
            name='Centre de prova',
            normalized_name='centre de prova',
            address='Carrer Vell, 1',
            contact_person='Contacte privat',
            contact_email='privat@example.org',
        )
        self.service = Service.objects.create(
            entity=self.entity,
            category='food',
            schedule='Dilluns',
        )
        self.staff = get_user_model().objects.create_user(
            username='reviewer', password='test-pass-123', is_staff=True
        )

    def submit_data(self, **changes):
        response = self.client.get(reverse('public_update'), {'entity': self.entity.pk})
        data = {
            key: '' if value is None else value
            for key, value in response.context['form'].initial.items()
        }
        data.update({
            'entity': str(self.entity.pk),
            'submitter_name': 'Persona de contacte',
            'submitter_email': '',
        })
        data.update(changes)
        return data

    def create_update(self, **changes):
        response = self.client.post(reverse('public_update'), self.submit_data(**changes))
        self.assertEqual(response.status_code, 200)
        return EntityUpdateRequest.objects.get()

    def test_public_submission_waits_for_review_and_does_not_expose_private_email(self):
        response = self.client.get(reverse('public_update'), {'entity': self.entity.pk})

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.entity.contact_email)
        response = self.client.post(
            reverse('public_update'),
            self.submit_data(name='Centre actualitzat', address='Carrer Nou, 2'),
        )

        self.assertContains(response, 'Hemos recibido la actualización')
        self.entity.refresh_from_db()
        update = EntityUpdateRequest.objects.get()
        self.assertEqual(self.entity.name, 'Centre de prova')
        self.assertEqual(self.entity.address, 'Carrer Vell, 1')
        self.assertEqual(update.status, EntityUpdateRequest.Status.PENDING)
        self.assertEqual(update.original_data['entity']['contact_email'], 'privat@example.org')
        self.assertEqual(update.proposed_data['entity']['contact_email'], 'privat@example.org')
        self.assertFalse(EntityEvent.objects.exists())

    def test_only_staff_can_review_requests(self):
        update = self.create_update(name='Centre nou')

        response = self.client.get(
            reverse('backoffice:entity_update_review', args=[update.pk])
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response['Location'])

    def test_staff_approval_applies_entity_and_service_details_with_audit_event(self):
        update = self.create_update(
            name='Centre nou',
            address='Carrer Nou, 2',
            program='sis',
            latitude='41.38',
            longitude='2.17',
            update_contact_details='on',
            contact_person='Nou contacte',
            contact_email='nou@example.org',
            service_food_schedule='De dilluns a divendres',
            service_food_detail_meals='Esmorzar i dinar',
        )
        self.client.force_login(self.staff)
        url = reverse('backoffice:entity_update_review', args=[update.pk])

        response = self.client.post(
            url, {'action': 'approve', 'note': 'Verificat amb l’entitat'}
        )

        self.assertRedirects(response, url)
        self.entity.refresh_from_db()
        self.service.refresh_from_db()
        update.refresh_from_db()
        event = EntityEvent.objects.get()
        self.assertEqual(self.entity.name, 'Centre nou')
        self.assertEqual(self.entity.normalized_name, 'centre nou')
        self.assertEqual(self.entity.address, 'Carrer Nou, 2')
        self.assertEqual(self.entity.program, 'sis')
        self.assertEqual((self.entity.latitude, self.entity.longitude), (41.38, 2.17))
        self.assertEqual(self.entity.contact_person, 'Nou contacte')
        self.assertEqual(self.entity.contact_email, 'nou@example.org')
        self.assertEqual(self.service.schedule, 'De dilluns a divendres')
        self.assertEqual(self.service.details['meals'], 'Esmorzar i dinar')
        self.assertEqual(update.status, EntityUpdateRequest.Status.APPROVED)
        self.assertEqual(event.source, EntityEvent.Source.PUBLIC)
        self.assertEqual(event.user, self.staff)
        self.assertEqual(event.update_request, update)
        self.assertTrue(any(change['field'] == 'address' for change in event.changes))
        self.assertTrue(any(
            change['field'] == 'services.food.details.meals'
            for change in event.changes
        ))

    def test_reject_requires_reason_and_keeps_proposal_in_history(self):
        update = self.create_update(name='Centre nou')
        self.client.force_login(self.staff)
        url = reverse('backoffice:entity_update_review', args=[update.pk])

        response = self.client.post(url, {'action': 'reject', 'note': ''})

        self.assertEqual(response.status_code, 200)
        update.refresh_from_db()
        self.assertEqual(update.status, EntityUpdateRequest.Status.PENDING)

        response = self.client.post(
            url, {'action': 'reject', 'note': 'Cal confirmar les dades'}
        )

        self.assertRedirects(response, url)
        update.refresh_from_db()
        self.entity.refresh_from_db()
        self.assertEqual(update.status, EntityUpdateRequest.Status.REJECTED)
        self.assertEqual(update.review_note, 'Cal confirmar les dades')
        self.assertEqual(self.entity.name, 'Centre de prova')
        self.assertFalse(EntityEvent.objects.exists())

    def test_approval_detects_changes_made_after_submission(self):
        update = self.create_update(address='Carrer proposat, 2')
        self.entity.address = 'Carrer editat per l’equip, 3'
        self.entity.save(update_fields=['address', 'updated_at'])
        self.client.force_login(self.staff)

        response = self.client.post(
            reverse('backoffice:entity_update_review', args=[update.pk]),
            {'action': 'approve', 'note': ''},
        )

        self.assertRedirects(
            response, reverse('backoffice:entity_update_review', args=[update.pk])
        )
        self.entity.refresh_from_db()
        update.refresh_from_db()
        self.assertEqual(self.entity.address, 'Carrer editat per l’equip, 3')
        self.assertEqual(update.status, EntityUpdateRequest.Status.PENDING)
        self.assertFalse(EntityEvent.objects.exists())

    def test_tampered_form_baseline_is_rejected(self):
        data = self.submit_data(name='Centre nou')
        data['baseline'] = 'tampered-token'

        response = self.client.post(reverse('public_update'), data)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(EntityUpdateRequest.objects.exists())
        self.assertContains(response, 'El formulario ha caducado o no es válido')
