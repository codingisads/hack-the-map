from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from entities.models import Entity, EntityEvent, Service, ServiceCategory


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
        self.assertContains(response, '<span class="bo-entity-name">Entitat de prova</span>')
        self.assertContains(response, 'aria-label="Editar Entitat de prova"')
        self.assertContains(response, reverse('backoffice:entity_edit', args=[self.entity.pk]))
        self.assertContains(response, 'Historial de importaciones')
        self.assertContains(response, reverse('entities:import_history'))

    def test_entity_list_searches_name_address_and_city(self):
        self.client.force_login(self.user)
        self.entity.city = 'Barcelona'
        self.entity.save(update_fields=['city'])
        other = Entity.objects.create(
            name='Otra entidad',
            normalized_name='otra entidad',
            address='Avenida Central',
        )

        for query in ('Entitat de prova', 'Carrer Major', 'Barcelona'):
            with self.subTest(query=query):
                response = self.client.get(
                    reverse('backoffice:entity_list'), {'q': query}
                )
                self.assertContains(response, 'Entitat de prova')
                self.assertNotContains(response, other.name)
                self.assertEqual(response.context['query'], query)

    def test_entity_list_search_no_results_has_clear_action(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse('backoffice:entity_list'), {'q': 'does not exist'}
        )

        self.assertContains(response, 'No encontramos coincidencias')
        self.assertContains(response, 'Mostrar todas las entidades')

    def test_entity_list_sorts_columns_ascending_and_descending(self):
        self.client.force_login(self.user)
        self.entity.name = 'Zulu entity'
        self.entity.save(update_fields=['name'])
        first = Entity.objects.create(
            name='Alpha entity',
            normalized_name='alpha entity',
            address='Main Street',
            city='Barcelona',
        )

        ascending = self.client.get(
            reverse('backoffice:entity_list'),
            {'sort': 'name', 'direction': 'asc'},
        )
        descending = self.client.get(
            reverse('backoffice:entity_list'),
            {'sort': 'name', 'direction': 'desc'},
        )

        self.assertEqual(
            [entity.pk for entity in ascending.context['page_obj'].object_list],
            [first.pk, self.entity.pk],
        )
        self.assertEqual(
            [entity.pk for entity in descending.context['page_obj'].object_list],
            [self.entity.pk, first.pk],
        )
        self.assertContains(ascending, 'aria-sort="ascending"')
        self.assertContains(descending, 'aria-sort="descending"')

    def test_entity_list_paginates_at_30_and_preserves_filters(self):
        self.client.force_login(self.user)
        for index in range(31):
            Entity.objects.create(
                name=f'Entidad {index:02d}',
                normalized_name=f'entidad {index:02d}',
            )

        first_page = self.client.get(
            reverse('backoffice:entity_list'),
            {'q': 'Entidad', 'sort': 'name', 'direction': 'asc'},
        )
        second_page = self.client.get(
            reverse('backoffice:entity_list'),
            {'q': 'Entidad', 'sort': 'name', 'direction': 'asc', 'page': '2'},
        )

        self.assertEqual(first_page.context['page_obj'].paginator.per_page, 30)
        self.assertEqual(len(first_page.context['page_obj'].object_list), 30)
        self.assertEqual(len(second_page.context['page_obj'].object_list), 1)
        self.assertContains(first_page, 'page=2')

    def test_edit_page_loads(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse('backoffice:entity_edit', args=[self.entity.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Dirección')
        self.assertContains(response, 'Horario')
        self.assertNotContains(response, '· Horario')
        self.assertContains(response, 'Eliminar entidad')

    def test_create_page_links_and_creates_entity(self):
        self.client.force_login(self.user)

        list_response = self.client.get(reverse('backoffice:entity_list'))
        self.assertContains(list_response, 'Crear entidad nueva')
        self.assertContains(
            list_response, reverse('backoffice:entity_create')
        )

        create_response = self.client.get(reverse('backoffice:entity_create'))
        self.assertEqual(create_response.status_code, 200)
        self.assertContains(create_response, 'NUEVA ENTIDAD')
        self.assertContains(create_response, 'Ciudad')
        self.assertContains(create_response, 'Asesoramiento · Horario')
        self.assertContains(create_response, 'Descansar · Horario')

        category_indexes = {
            category: index
            for index, (category, _) in enumerate(ServiceCategory.choices)
        }
        data = self.entity_create_data({
            'name': 'Nueva entidad',
            'address': 'Carrer Nou, 10',
            'city': 'Barcelona',
            'contact_email': 'contacto@example.com',
        })
        data[f"schedules-{category_indexes['sleep']}-schedule"] = 'Todos los días'
        data[f"schedules-{category_indexes['rest']}-schedule"] = 'De 20 a 22 h'
        data[f"schedules-{category_indexes['hygiene']}-schedule"] = 'De 9 a 17 h'
        data[f"schedules-{category_indexes['advice']}-schedule"] = 'Martes de 10 a 14 h'
        response = self.client.post(
            reverse('backoffice:entity_create'),
            data,
        )

        entity = Entity.objects.get(name='Nueva entidad')
        self.assertEqual(entity.normalized_name, 'nueva entidad')
        self.assertEqual(entity.address, 'Carrer Nou, 10')
        self.assertEqual(entity.city, 'Barcelona')
        self.assertEqual(
            dict(entity.services.values_list('category', 'schedule')),
            {
                'sleep': 'Todos los días',
                'rest': 'De 20 a 22 h',
                'hygiene': 'De 9 a 17 h',
                'advice': 'Martes de 10 a 14 h',
            },
        )
        self.assertRedirects(
            response, reverse('backoffice:entity_edit', args=[entity.pk])
        )
        event = entity.events.get()
        self.assertEqual(event.action, EntityEvent.Action.CREATED)
        self.assertEqual(event.source, EntityEvent.Source.MANUAL)
        self.assertEqual(event.user, self.user)

    @staticmethod
    def entity_create_data(fields):
        data = {
            'schedules-TOTAL_FORMS': str(len(ServiceCategory.choices)),
            'schedules-INITIAL_FORMS': '0',
            'schedules-MIN_NUM_FORMS': str(len(ServiceCategory.choices)),
            'schedules-MAX_NUM_FORMS': str(len(ServiceCategory.choices)),
        }
        data.update({
            f'schedules-{index}-schedule': ''
            for index in range(len(ServiceCategory.choices))
        })
        data.update(fields)
        return data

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

    def test_edit_marks_entity_for_printed_guide_and_records_change(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse('backoffice:entity_edit', args=[self.entity.pk]),
            {
                'name': self.entity.name,
                'address': self.entity.address,
                'in_printed_guide': 'on',
                'services-TOTAL_FORMS': '1',
                'services-INITIAL_FORMS': '1',
                'services-MIN_NUM_FORMS': '0',
                'services-MAX_NUM_FORMS': '1000',
                'services-0-id': str(self.service.pk),
                'services-0-entity': str(self.entity.pk),
                'services-0-schedule': self.service.schedule,
            },
        )

        self.entity.refresh_from_db()
        self.assertTrue(self.entity.in_printed_guide)
        self.assertIn(
            {'field': 'in_printed_guide', 'old': False, 'new': True},
            self.entity.events.get().changes,
        )

    def test_edit_soft_deletes_entity_and_records_event(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('backoffice:entity_edit', args=[self.entity.pk]),
            {'action': 'delete'},
        )

        self.assertRedirects(response, reverse('backoffice:entity_list'))
        self.entity.refresh_from_db()
        self.assertTrue(self.entity.is_deleted)
        self.assertIsNotNone(self.entity.deleted_at)
        self.assertFalse(Entity.objects.active().filter(pk=self.entity.pk).exists())
        event = self.entity.events.get(action=EntityEvent.Action.DELETED)
        self.assertEqual(event.source, EntityEvent.Source.MANUAL)
        self.assertEqual(event.user, self.user)


class RegistrationTests(TestCase):
    def registration_data(self, **overrides):
        data = {
            'username': 'new-member',
            'email': 'new-member@example.com',
            'password1': 'Orange-Tree-42!Blue',
            'password2': 'Orange-Tree-42!Blue',
        }
        data.update(overrides)
        return data

    def test_registration_creates_user_and_logs_them_in(self):
        response = self.client.post(
            reverse('register'), self.registration_data()
        )

        self.assertRedirects(response, reverse('backoffice:entity_list'))
        user = get_user_model().objects.get(username='new-member')
        self.assertEqual(user.email, 'new-member@example.com')
        self.assertTrue(user.check_password('Orange-Tree-42!Blue'))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(
            self.client.get(reverse('backoffice:entity_list')).status_code, 200
        )

    def test_registration_rejects_mismatched_passwords(self):
        response = self.client.post(
            reverse('register'),
            self.registration_data(password2='Different-Password-42!'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            get_user_model().objects.filter(username='new-member').exists()
        )
        self.assertTrue(response.context['form']['password2'].errors)

    def test_login_page_links_to_registration(self):
        response = self.client.get(reverse('login'))

        self.assertContains(response, reverse('register'))
