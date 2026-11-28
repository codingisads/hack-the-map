from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from entities.excel.importer import run_batch
from entities.models import ImportBatch


class Command(BaseCommand):
    help = 'Importa la exportación de Excel de Jotform (igual que al subirla desde el panel de administración).'

    def add_arguments(self, parser):
        parser.add_argument('path', type=Path, help='Ruta al archivo .xlsx')

    def handle(self, *args, path, **options):
        if not path.is_file():
            raise CommandError(f'No se encuentra el archivo: {path}')

        with path.open('rb') as fh:
            batch = ImportBatch(original_filename=path.name)
            batch.file.save(path.name, File(fh), save=True)
        run_batch(batch)

        for message in batch.messages:
            self.stdout.write(f'  - {message}')
        if batch.status == ImportBatch.Status.FAILED:
            raise CommandError('La importación ha fallado.')
        self.stdout.write(self.style.SUCCESS(
            f'Filas leídas: {batch.rows_read} | entidades creadas: {batch.entities_created} | '
            f'respuestas creadas: {batch.submissions_created}, actualizadas: {batch.submissions_updated}, '
            f'sin cambios: {batch.submissions_unchanged} | omitidas: {batch.rows_skipped}'
        ))
