import json
import tempfile
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from entities.models import Entity, EntityEvent, Service, Submission


class ExportPublicDataTests(TestCase):
    def setUp(self):
        self.entity = Entity.objects.create(
            name='Centro', normalized_name='centro', address='Carrer Major 1',
            latitude=41.38, longitude=2.17, in_printed_guide=True,
            contact_person='Persona Privada', contact_email='privada@example.org',
            other_addresses='Adreça interna',
        )
        Service.objects.create(entity=self.entity, category='food', access='direct', schedule='De 9 a 14 h')
        # Not on the map: no location.
        Entity.objects.create(name='Sin ubicación', normalized_name='sin ubicacion')
        Submission.objects.create(
            submission_id='1', entity=self.entity, submitted_at=timezone.now(),
            caller='Quien llamó', entity_name_raw='Centro', raw_hash='x',
        )
        EntityEvent.objects.create(entity=self.entity, action='created', source='import')
        get_user_model().objects.create_user('admin', password='x')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'public.json'

    def test_exports_only_public_map_data(self):
        call_command('export_public_data', str(self.path), stdout=StringIO())

        text = self.path.read_text(encoding='utf-8')
        models = {obj['model'] for obj in json.loads(text)}
        self.assertEqual(models, {'entities.entity', 'entities.service'})
        for private in ('Persona Privada', 'privada@example.org', 'Adreça interna', 'Quien llamó', 'Sin ubicación'):
            self.assertNotIn(private, text)

    def test_export_loads_back_into_an_empty_database(self):
        call_command('export_public_data', str(self.path), stdout=StringIO())
        Submission.objects.all().delete()
        Entity.objects.all().delete()

        call_command('loaddata', str(self.path), verbosity=0)

        entity = Entity.objects.get()
        self.assertEqual((entity.name, entity.address, entity.in_printed_guide), ('Centro', 'Carrer Major 1', True))
        self.assertEqual(entity.contact_email, '')
        self.assertEqual(entity.services.get().schedule, 'De 9 a 14 h')
