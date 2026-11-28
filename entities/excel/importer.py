"""Import the Jotform Excel export into Entity / Service / Submission.

Rules:
- Each row is a Submission, identified by its "Submission ID". Re-importing
  the same file is a no-op; a row whose content changed (edited in Jotform)
  updates the stored submission.
- Rows are grouped into entities by normalised name (see state.normalize_name),
  following manual merges.
- Rows are processed oldest first. A submission newer than the entity's last
  one becomes the entity's current state (empty fields keep the known value,
  see state.fill_blanks) and the differences are logged as an EntityEvent; an
  older one is stored for history only.
- Soft-deleted entities still receive submissions but stay deleted.
"""
import datetime
import hashlib
import json
import re
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

import openpyxl
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from openpyxl.utils.datetime import from_excel

from ..models import Access, Entity, EntityEvent, ImportBatch, Submission
from ..state import apply_state, fill_blanks, find_entity, normalize_name, snapshot
from .columns import GENERAL, HEALTH_LOCATIONS, SERVICES, validate_headers


class ImportFormatError(Exception):
    """The file is not an export with the expected layout."""

    def __init__(self, problems):
        self.problems = problems
        super().__init__('; '.join(problems))


@dataclass
class ImportResult:
    rows_read: int = 0
    entities_created: int = 0
    submissions_created: int = 0
    submissions_updated: int = 0
    submissions_unchanged: int = 0
    rows_skipped: int = 0
    messages: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Cell parsing
# ---------------------------------------------------------------------------

def clean(value):
    """Cell value as a stripped string ('' when empty)."""
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    return str(value).strip()


def parse_datetime(value):
    if isinstance(value, datetime.datetime):
        dt = value
    elif isinstance(value, (int, float)):
        dt = from_excel(value)
    else:
        text = clean(value)
        if not text:
            return None
        try:
            dt = datetime.datetime.fromisoformat(text)
        except ValueError:
            for fmt in ('%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M', '%d/%m/%Y', '%b %d, %Y'):
                try:
                    dt = datetime.datetime.strptime(text, fmt)
                    break
                except ValueError:
                    continue
            else:
                return None
    if timezone.is_naive(dt):
        dt = dt.replace(tzinfo=ZoneInfo(settings.TIME_ZONE))
    return dt


_COORDS = re.compile(r'(-?\d{1,3}\.\d+)\s*[,;\s]\s*(-?\d{1,3}\.\d+)')


def parse_coordinates(value):
    match = _COORDS.search(clean(value))
    if not match:
        return None, None
    lat, lng = float(match.group(1)), float(match.group(2))
    if -90 <= lat <= 90 and -180 <= lng <= 180:
        return lat, lng
    return None, None


def parse_postal_code(value):
    text = clean(value)
    # Excel stored Barcelona postcodes as numbers: 8018 -> 08018
    return text.zfill(5) if text.isdigit() and len(text) == 4 else text


def parse_access(value):
    text = normalize_name(clean(value))
    if not text:
        return Access.UNKNOWN
    if text == 'no' or text.startswith('no '):
        return Access.NO
    if 'derivacio' in text:
        return Access.REFERRAL
    if 'acces directe' in text:
        return Access.DIRECT
    if text.startswith(('si', 'yes')):
        return Access.YES
    return Access.UNKNOWN


def parse_url(value):
    text = clean(value)
    return text if text.startswith(('http://', 'https://')) else ''


# ---------------------------------------------------------------------------
# Row -> state
# ---------------------------------------------------------------------------

def cell(row, index):
    return row[index] if index < len(row) else None


def parse_row(row):
    """Build the normalised state dict (see entities.state) from one row."""
    get = lambda key: clean(cell(row, GENERAL[key][0]))  # noqa: E731
    lat, lng = parse_coordinates(cell(row, GENERAL['coordinates'][0]))

    entity = {
        'name': get('name') or get('short_name'),
        'short_name': get('short_name'),
        'address': get('address'),
        'how_to_get_there': get('how_to_get_there'),
        'city': get('city'),
        'postal_code': parse_postal_code(cell(row, GENERAL['postal_code'][0])),
        'latitude': lat,
        'longitude': lng,
        'google_maps_url': parse_url(cell(row, GENERAL['google_maps_url'][0])),
        'contact_person': get('contact_person'),
        'contact_email': get('contact_email'),
        'other_addresses': get('other_addresses'),
    }

    services = {}
    for category, columns in SERVICES.items():
        service = {'details': {}}
        for name, (index, _header) in columns.items():
            value = clean(cell(row, index))
            if name == 'access':
                service['access'] = parse_access(value)
            elif name.startswith('details.'):
                if value:
                    service['details'][name.removeprefix('details.')] = value
            else:
                service[name] = value
        if 'access' not in service:  # "Altres": free text means the service exists
            service['access'] = Access.YES if service['details'].get('description') else Access.UNKNOWN
        services[category] = service

    locations = []
    for columns in HEALTH_LOCATIONS:
        location = {name: clean(cell(row, index)) for name, (index, _h) in columns.items()}
        if not any(location.values()):
            continue
        lat, lng = parse_coordinates(location.pop('coordinates'))
        location.update(latitude=lat, longitude=lng)
        locations.append(location)
    if locations:
        services['health']['details']['locations'] = locations

    return {'entity': entity, 'services': services}


def raw_cells(header, row):
    """Non-empty cells with their header, kept verbatim for history."""
    return [
        {'col': i, 'header': clean(header[i]) if i < len(header) else '', 'value': clean(v)}
        for i, v in enumerate(row)
        if clean(v)
    ]


def submission_key(row, submitted_at, name):
    sid = clean(cell(row, GENERAL['submission_id'][0]))
    if sid:
        return sid
    # Fallback for rows without ID: stable hash of date + name.
    basis = f'{submitted_at.isoformat() if submitted_at else ""}|{normalize_name(name)}'
    return 'auto-' + hashlib.sha1(basis.encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Workbook import
# ---------------------------------------------------------------------------

def read_rows(file):
    workbook = openpyxl.load_workbook(file, read_only=True, data_only=True)
    try:
        sheet = workbook.worksheets[0]
        rows = sheet.iter_rows(values_only=True)
        header = next(rows, None)
        if header is None:
            raise ImportFormatError(['El archivo está vacío.'])
        problems = validate_headers(header)
        if problems:
            raise ImportFormatError(problems)
        data = [r for r in rows if any(clean(v) for v in r)]
    finally:
        workbook.close()
    return list(header), data


def import_workbook(file, batch=None):
    """Import an Excel export (path or file object). Returns an ImportResult."""
    header, rows = read_rows(file)
    result = ImportResult(rows_read=len(rows))

    prepared = []
    for line, row in enumerate(rows, start=2):
        submitted_at = parse_datetime(cell(row, GENERAL['submitted_at'][0]))
        state = parse_row(row)
        name = state['entity']['name']
        if not name:
            result.rows_skipped += 1
            result.messages.append(f'Fila {line}: falta el nombre de la entidad; se ha omitido.')
            continue
        if submitted_at is None:
            result.rows_skipped += 1
            result.messages.append(f'Fila {line} ({name}): fecha no válida; se ha omitido.')
            continue
        raw = raw_cells(header, row)
        prepared.append({
            'line': line,
            'submitted_at': submitted_at,
            'caller': clean(cell(row, GENERAL['caller'][0])),
            'state': state,
            'raw': raw,
            'hash': hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest(),
            'key': submission_key(row, submitted_at, name),
        })

    prepared.sort(key=lambda p: p['submitted_at'])
    for item in prepared:
        try:
            with transaction.atomic():
                _import_one(item, batch, result)
        except Exception as exc:  # keep importing the remaining rows
            result.rows_skipped += 1
            result.messages.append(f'Fila {item["line"]}: error inesperat ({exc}).')
    return result


def _import_one(item, batch, result):
    state, submitted_at = item['state'], item['submitted_at']
    name = state['entity']['name']

    submission = Submission.objects.filter(submission_id=item['key']).select_related('entity').first()
    if submission and submission.raw_hash == item['hash']:
        result.submissions_unchanged += 1
        return

    created = False
    if submission:
        entity = submission.entity.resolve()
    else:
        entity = find_entity(name)
        if entity is None:
            entity = Entity(name=name, in_printed_guide=True)
            created = True

    if created:
        apply_state(entity, state)
        entity.last_submission_at = submitted_at
        entity.save(update_fields=['last_submission_at'])
        result.entities_created += 1

    fields = dict(
        entity=entity, import_batch=batch, submitted_at=submitted_at,
        caller=item['caller'], entity_name_raw=name, raw_data=item['raw'], raw_hash=item['hash'], parsed=state,
    )
    if submission:
        for key, value in fields.items():
            setattr(submission, key, value)
        submission.save()
        result.submissions_updated += 1
        note = 'Respuesta editada en el formulario y reimportada.'
    else:
        submission = Submission.objects.create(submission_id=item['key'], **fields)
        result.submissions_created += 1
        note = ''

    event = dict(entity=entity, source=EntityEvent.Source.IMPORT, submission=submission,
                 occurred_at=submitted_at, note=note)
    if created:
        EntityEvent.objects.create(action=EntityEvent.Action.CREATED, **event)
    elif entity.last_submission_at is None or submitted_at >= entity.last_submission_at:
        changes = apply_state(entity, fill_blanks(state, snapshot(entity)))
        entity.last_submission_at = submitted_at
        entity.save(update_fields=['last_submission_at'])
        EntityEvent.objects.create(action=EntityEvent.Action.UPDATED, changes=changes, **event)
    else:
        EntityEvent.objects.create(action=EntityEvent.Action.HISTORICAL, **event)


def run_batch(batch):
    """Import the file attached to an ImportBatch and store the outcome on it."""
    try:
        with batch.file.open('rb') as fh:
            result = import_workbook(fh, batch=batch)
    except ImportFormatError as exc:
        batch.status = ImportBatch.Status.FAILED
        batch.messages = ['El archivo no tiene el formato esperado:'] + exc.problems
    except Exception as exc:
        batch.status = ImportBatch.Status.FAILED
        batch.messages = [f'No se ha podido leer el archivo: {exc}']
    else:
        batch.status = ImportBatch.Status.DONE
        for key in ('rows_read', 'entities_created', 'submissions_created',
                    'submissions_updated', 'submissions_unchanged', 'rows_skipped', 'messages'):
            setattr(batch, key, getattr(result, key))
    batch.save()
    return batch
