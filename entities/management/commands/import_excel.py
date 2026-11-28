from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from entities.excel.importer import run_batch
from entities.models import ImportBatch


class Command(BaseCommand):
    help = 'Import the Jotform Excel export (same as uploading it in the backoffice).'

    def add_arguments(self, parser):
        parser.add_argument('path', type=Path, help='Path to the .xlsx file')

    def handle(self, *args, path, **options):
        if not path.is_file():
            raise CommandError(f'File not found: {path}')

        with path.open('rb') as fh:
            batch = ImportBatch(original_filename=path.name)
            batch.file.save(path.name, File(fh), save=True)
        run_batch(batch)

        for message in batch.messages:
            self.stdout.write(f'  - {message}')
        if batch.status == ImportBatch.Status.FAILED:
            raise CommandError('Import failed.')
        self.stdout.write(self.style.SUCCESS(
            f'Rows read: {batch.rows_read} | entities created: {batch.entities_created} | '
            f'submissions created: {batch.submissions_created}, updated: {batch.submissions_updated}, '
            f'unchanged: {batch.submissions_unchanged} | skipped: {batch.rows_skipped}'
        ))
