"""Export only what the public map shows, as a fixture for ``loaddata``.

Used to fill the production database (the public demo) without personal
data: entities on the map with their public fields and their services.
Left out: contact person and e-mail, other addresses, Excel submissions
(who called, raw rows), the change history, imports, update requests and
users.

    python manage.py export_public_data public_data.json
    # then, against the production database:
    python manage.py loaddata public_data.json
"""
from pathlib import Path

from django.core import serializers
from django.core.management.base import BaseCommand, CommandError
from django.db import models

from entities.models import Service
from geomap.api import PUBLIC_SERVICE_FIELDS, map_entities

ENTITY_FIELDS = [
    'name', 'normalized_name', 'short_name', 'address', 'how_to_get_there', 'city',
    'postal_code', 'latitude', 'longitude', 'google_maps_url', 'last_submission_at',
    'in_printed_guide', 'created_at', 'updated_at',
]
SERVICE_FIELDS = ['entity', 'category', 'access', *PUBLIC_SERVICE_FIELDS]


class Command(BaseCommand):
    help = 'Exports the public map data (no personal data) as a loaddata fixture.'

    def add_arguments(self, parser):
        parser.add_argument('output', help='JSON file to write (keep it out of the repository).')

    def handle(self, *args, output, **options):
        entities = list(map_entities().order_by('pk'))
        services = list(Service.objects.filter(entity__in=entities).order_by('pk'))
        # SQLite ignores max_length; PostgreSQL rejects the whole load.
        too_long = [
            f'{obj._meta.model_name} {obj.pk}: {field.name} = {getattr(obj, field.attname)!r}'
            for obj in [*entities, *services]
            for field in obj._meta.concrete_fields
            if field.name in ENTITY_FIELDS + SERVICE_FIELDS and isinstance(field, models.CharField)
            and len(getattr(obj, field.attname) or '') > field.max_length
        ]
        if too_long:
            raise CommandError(
                'Values longer than the field allows (fix them in the backoffice first):\n  '
                + '\n  '.join(too_long)
            )
        # `fields` is shared by both models; each one only has its own names.
        data = serializers.serialize(
            'json', [*entities, *services], fields=ENTITY_FIELDS + SERVICE_FIELDS,
            indent=1, ensure_ascii=False,
        )
        Path(output).write_text(data, encoding='utf-8')
        self.stdout.write(self.style.SUCCESS(
            f'{len(entities)} entities and {len(services)} services written to {output}.'
        ))
