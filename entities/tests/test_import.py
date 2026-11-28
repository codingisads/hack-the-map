import datetime
import io
import shutil
import tempfile

import openpyxl
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from entities.excel.columns import GENERAL, SERVICES, all_expected_columns
from entities.excel.importer import ImportFormatError, import_workbook
from entities.models import Access, Entity, EntityEvent, ImportBatch, Submission

N_COLUMNS = 172


def make_header():
    header = [f'extra {i}' for i in range(N_COLUMNS)]
    for index, expected in all_expected_columns():
        header[index] = expected
    return header


def make_row(sid, name, date, **cells):
    """Row with the given values; keys are GENERAL names or 'category.field'."""
    row = [None] * N_COLUMNS
    row[GENERAL['submission_id'][0]] = sid
    row[GENERAL['name'][0]] = name
    row[GENERAL['submitted_at'][0]] = date
    for key, value in cells.items():
        if '.' in key:
            category, field = key.split('.', 1)
            columns = SERVICES[category]
            column = columns.get(field) or columns[f'details.{field}']
            row[column[0]] = value
        else:
            row[GENERAL[key][0]] = value
    return row


def make_workbook(rows, header=None):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(header or make_header())
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return buffer


D1 = datetime.datetime(2023, 1, 10, 10, 0)
D2 = datetime.datetime(2024, 5, 3, 12, 30)
D0 = datetime.datetime(2022, 2, 1, 9, 0)


class ImportTests(TestCase):
    def first_row(self, **extra):
        cells = dict(
            address='Carrer Major, 1', coordinates='41.38, 2.17', postal_code=8001,
            contact_email='a@example.org', **{'food.access': "Sí, d'accés directe",
                                              'food.schedule': 'Dilluns 9-14',
                                              'food.meals': 'Esmorzar\nDinar'},
        )
        cells.update(extra)
        return make_row('1001', 'CAS Sants', D1, **cells)

    def test_creates_entity_services_submission_and_event(self):
        result = import_workbook(make_workbook([self.first_row()]))

        self.assertEqual((result.entities_created, result.submissions_created), (1, 1))
        entity = Entity.objects.get()
        self.assertEqual(entity.normalized_name, 'cas sants')
        self.assertEqual(entity.postal_code, '08001')
        self.assertEqual((entity.latitude, entity.longitude), (41.38, 2.17))
        food = entity.services.get(category='food')
        self.assertEqual(food.access, Access.DIRECT)
        self.assertEqual(food.details['meals'], 'Esmorzar\nDinar')
        self.assertEqual(entity.services.count(), len(SERVICES))
        self.assertEqual(entity.events.get().action, EntityEvent.Action.CREATED)

    def test_reimport_is_idempotent(self):
        import_workbook(make_workbook([self.first_row()]))
        result = import_workbook(make_workbook([self.first_row()]))

        self.assertEqual(result.submissions_unchanged, 1)
        self.assertEqual(result.submissions_created, 0)
        self.assertEqual(Submission.objects.count(), 1)
        self.assertEqual(EntityEvent.objects.count(), 1)

    def test_name_variants_are_grouped(self):
        rows = [self.first_row(), make_row('1002', 'CAS SANTS.', D2)]
        import_workbook(make_workbook(rows))

        self.assertEqual(Entity.objects.count(), 1)
        self.assertEqual(Entity.objects.get().submissions.count(), 2)

    def test_newer_submission_updates_and_keeps_blank_fields(self):
        newer = make_row('1002', 'CAS Sants', D2, address='Carrer Nou, 2',
                         **{'food.access': 'No', 'sleep.access': ''})
        import_workbook(make_workbook([newer, self.first_row()]))  # order in file irrelevant

        entity = Entity.objects.get()
        self.assertEqual(entity.address, 'Carrer Nou, 2')
        self.assertEqual(entity.postal_code, '08001')        # blank -> kept
        self.assertEqual(entity.contact_email, 'a@example.org')
        food = entity.services.get(category='food')
        self.assertEqual(food.access, Access.NO)             # answered -> replaced
        self.assertEqual(food.schedule, '')
        event = entity.events.get(action=EntityEvent.Action.UPDATED)
        fields = {c['field']: c for c in event.changes}
        self.assertEqual(fields['address']['old'], 'Carrer Major, 1')
        self.assertEqual(fields['services.food.access']['new'], 'no')
        self.assertNotIn('postal_code', fields)

    def test_older_submission_is_history_only(self):
        import_workbook(make_workbook([self.first_row()]))
        import_workbook(make_workbook([make_row('1000', 'CAS Sants', D0, address='Antiga')]))

        entity = Entity.objects.get()
        self.assertEqual(entity.address, 'Carrer Major, 1')
        self.assertTrue(entity.events.filter(action=EntityEvent.Action.HISTORICAL).exists())

    def test_edited_submission_is_updated(self):
        import_workbook(make_workbook([self.first_row()]))
        result = import_workbook(make_workbook([self.first_row(address='Carrer Corregit, 1')]))

        self.assertEqual(result.submissions_updated, 1)
        self.assertEqual(Entity.objects.get().address, 'Carrer Corregit, 1')

    def test_soft_deleted_entity_stays_deleted(self):
        import_workbook(make_workbook([self.first_row()]))
        entity = Entity.objects.get()
        entity.soft_delete()
        import_workbook(make_workbook([make_row('1002', 'CAS Sants', D2)]))

        entity.refresh_from_db()
        self.assertTrue(entity.is_deleted)
        self.assertEqual(entity.submissions.count(), 2)
        self.assertFalse(Entity.objects.active().exists())

    def test_merged_entity_routes_to_target(self):
        import_workbook(make_workbook([self.first_row(), make_row('2001', 'CAS Sants Nou', D1)]))
        target = Entity.objects.get(normalized_name='cas sants')
        duplicate = Entity.objects.get(normalized_name='cas sants nou')
        duplicate.merged_into = target
        duplicate.save()
        import_workbook(make_workbook([make_row('2002', 'CAS Sants Nou', D2)]))

        self.assertEqual(Submission.objects.get(submission_id='2002').entity, target)

    def test_rows_without_name_are_skipped(self):
        result = import_workbook(make_workbook([make_row('3001', None, D1)]))
        self.assertEqual(result.rows_skipped, 1)
        self.assertFalse(Entity.objects.exists())

    def test_unexpected_layout_is_rejected(self):
        header = make_header()
        header[GENERAL['name'][0]] = 'Something else'
        with self.assertRaises(ImportFormatError):
            import_workbook(make_workbook([self.first_row()], header=header))
        self.assertFalse(Entity.objects.exists())


class UploadViewTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        self.user = get_user_model().objects.create_user('staff', password='test-pass-123')

    def test_requires_login(self):
        response = self.client.get(reverse('entities:import_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response['Location'])

    def test_import_history_requires_login(self):
        response = self.client.get(reverse('entities:import_history'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response['Location'])

    def test_import_history_page_loads(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('entities:import_history'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Histórico de importaciones')

    def test_upload_imports_file(self):
        self.client.force_login(self.user)
        data = make_workbook([make_row('1001', 'Menjador Navas', D1)]).read()
        upload = SimpleUploadedFile('export.xlsx', data)
        with override_settings(MEDIA_ROOT=self.media):
            response = self.client.post(reverse('entities:import_list'), {'file': upload})

        batch = ImportBatch.objects.get()
        self.assertRedirects(response, reverse('entities:import_detail', args=[batch.pk]))
        self.assertEqual(batch.status, ImportBatch.Status.DONE)
        self.assertEqual(batch.uploaded_by, self.user)
        self.assertEqual(Entity.objects.get().name, 'Menjador Navas')

    def test_rejects_non_xlsx(self):
        self.client.force_login(self.user)
        upload = SimpleUploadedFile('export.csv', b'a,b')
        response = self.client.post(reverse('entities:import_list'), {'file': upload})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ImportBatch.objects.exists())
