"""Entity state as a plain dict: build it, compare two of them, apply one.

The same structure is produced by the Excel parser (``Submission.parsed``) and
by ``snapshot(entity)``, so imports and manual edits share the diff/apply logic.

    {
        "entity": {"name": ..., "address": ..., ...},
        "services": {"food": {"access": ..., "schedule": ..., "details": {...}}, ...},
    }
"""
import json
import re
import unicodedata

from .models import Entity, Service

ENTITY_FIELDS = [
    'name', 'short_name', 'address', 'how_to_get_there', 'city', 'postal_code',
    'latitude', 'longitude', 'google_maps_url', 'contact_person', 'contact_email',
    'other_addresses',
]

SERVICE_FIELDS = [
    'access', 'referral_required', 'schedule', 'appointment', 'appointment_how',
    'women_service', 'women_schedule', 'pets', 'pets_schedule', 'observations', 'details',
]


def normalize_name(name):
    """'CAS Sants' / 'CAS SANTS' / 'Cas  Sants.' -> 'cas sants'."""
    text = unicodedata.normalize('NFKD', name or '')
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r'[^a-z0-9]+', ' ', text.lower())
    return text.strip()


def snapshot(entity):
    services = {
        s.category: {f: getattr(s, f) for f in SERVICE_FIELDS}
        for s in entity.services.all()
    }
    return {
        'entity': {f: getattr(entity, f) for f in ENTITY_FIELDS},
        'services': services,
    }


def _empty(value):
    return None if value in (None, '', [], {}) else value


def flatten(state):
    out = {}
    for field, value in state.get('entity', {}).items():
        out[field] = _empty(value)
    for category, service in state.get('services', {}).items():
        for field, value in service.items():
            if field == 'details':
                for key, detail in (value or {}).items():
                    out[f'services.{category}.details.{key}'] = _empty(detail)
            else:
                out[f'services.{category}.{field}'] = _empty(value)
    return out


def diff(old_state, new_state):
    """List of {field, old, new} for every value that differs."""
    old, new = flatten(old_state), flatten(new_state)
    changes = []
    for field in sorted(old.keys() | new.keys()):
        a, b = old.get(field), new.get(field)
        if json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True):
            changes.append({'field': field, 'old': a, 'new': b})
    return changes


def fill_blanks(new_state, current_state):
    """State to apply from a newer submission without losing known data.

    Callers often leave fields empty that they did not re-check, so:
    - general fields: an empty value keeps the current one;
    - services: an unanswered section (no access value) keeps the current
      service; an answered one (even "No") replaces it completely.
    """
    entity = dict(new_state['entity'])
    for field, value in current_state.get('entity', {}).items():
        if _empty(entity.get(field)) is None and _empty(value) is not None:
            entity[field] = value

    services = {}
    for category, service in new_state['services'].items():
        current = current_state.get('services', {}).get(category)
        services[category] = current if (not service.get('access') and current) else service
    return {'entity': entity, 'services': services}


def apply_state(entity, state):
    """Write ``state`` onto ``entity`` and its services. Returns the diff applied."""
    changes = diff(snapshot(entity), state) if entity.pk else []

    for field, value in state.get('entity', {}).items():
        if field not in ENTITY_FIELDS:
            continue
        if value is None and field not in ('latitude', 'longitude'):
            value = ''  # text fields are never NULL
        setattr(entity, field, value)
    entity.normalized_name = normalize_name(entity.name)
    entity.save()

    for category, service in state.get('services', {}).items():
        defaults = {f: (service.get(f) or ({} if f == 'details' else '')) for f in SERVICE_FIELDS}
        Service.objects.update_or_create(entity=entity, category=category, defaults=defaults)

    return changes


def find_entity(name):
    """Existing entity for this name (following merges), or None."""
    entity = Entity.objects.filter(normalized_name=normalize_name(name)).order_by('pk').first()
    return entity.resolve() if entity else None
