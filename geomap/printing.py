"""Data for the printable pages (selection sheet and poster).

Modelled on Arrels' paper street guide: the number on the map matches the
number of the entry printed on the page. Both are for people living on the
street, so they only carry the essentials: address, how to get there, and per
service its schedule, referral and women / dog flags. The poster lists
entries by need (one section per service); the selection sheet by entity.
"""
from django.db.models import Prefetch
from django.template.defaultfilters import truncatechars

from entities.models import AVAILABLE_ACCESS, Access, Entity, Service, ServiceCategory
from entities.state import normalize_name

from .api import ACCESS_LABELS, CATEGORY_LABELS

# Area shown on the poster map (south, west, north, east): Barcelona
POSTER_BOUNDS = (41.32, 2.05, 41.47, 2.26)
POSTER_SCHEDULE_CHARS = 150  # schedules are shortened on the poster

# Poster sections, by need (like the paper guide). Left out: "Otros" (not a
# need) and advice / employment (less urgent on the street, and too many
# entries to fit on the page).
POSTER_SECTIONS = [
    ('sleep', 'Dormir'),
    ('food', 'Comer'),
    ('rest', 'Descansar durante el día'),
    ('hygiene', 'Higiene personal'),
    ('storage', 'Guardar tus cosas'),
    ('health', 'Ir al médico'),
    ('drugs', 'Drogodependencias'),
]
POSTER_CATEGORIES = [category for category, _ in POSTER_SECTIONS]

CATEGORY_ORDER = [value for value, _ in ServiceCategory.choices]


def format_distance(meters):
    if meters is None:
        return ''
    if meters < 1000:
        return f'{max(10, round(meters / 10) * 10)} m'
    return f'{meters / 1000:.1f} km'.replace('.', ',')


def is_yes(text):
    return normalize_name(text).startswith('si')


def has_women_service(text):
    normalized = normalize_name(text)
    return normalized.startswith('si') or (bool(normalized) and not normalized.startswith('no') and 'dones' in normalized)


def _service_card(service):
    schedule = ' '.join(service.schedule.split())
    return {
        'category': service.category,
        'label': CATEGORY_LABELS[service.category],
        'access': service.access,
        'access_label': ACCESS_LABELS.get(service.access, service.get_access_display()),
        'needs_referral': service.access == Access.REFERRAL,
        'women': has_women_service(service.women_service),
        'dog': is_yes(service.pets),
        'schedule': schedule,
        'schedule_short': truncatechars(schedule, POSTER_SCHEDULE_CHARS),
    }


def build_cards(entity_ids, distances=None):
    """Numbered cards for the given entity ids, keeping their order."""
    distances = distances or {}
    entities = Entity.objects.filter(pk__in=entity_ids).prefetch_related(
        Prefetch('services', queryset=Service.objects.filter(access__in=AVAILABLE_ACCESS),
                 to_attr='available_services'),
    )
    by_id = {entity.pk: entity for entity in entities}
    cards = []
    for number, entity_id in enumerate(entity_ids, start=1):
        entity = by_id.get(entity_id)
        if entity is None:
            continue
        services = sorted(entity.available_services, key=lambda s: CATEGORY_ORDER.index(s.category))
        service_cards = [_service_card(service) for service in services]
        cards.append({
            'number': number,
            'id': entity.pk,
            'name': entity.name,
            'address': entity.address,
            'locality': ' '.join(filter(None, [entity.postal_code, entity.city])),
            'how_to_get_there': ' '.join(entity.how_to_get_there.split()),
            'lat': entity.latitude,
            'lng': entity.longitude,
            'distance': format_distance(distances.get(entity_id)),
            'services': service_cards,
            'women': any(s['women'] for s in service_cards),
            'dog': any(s['dog'] for s in service_cards),
        })
    return cards


def sections(cards):
    """Poster back: one section per need, each with the cards offering it."""
    result = []
    for category, title in POSTER_SECTIONS:
        entries = []
        for card in cards:
            service = next((s for s in card['services'] if s['category'] == category), None)
            if service:
                entries.append({'card': card, 'service': service})
        if entries:
            result.append({'category': category, 'title': title, 'entries': entries})
    return result


def poster_cards(cards):
    """Keep only the services shown on the poster, drop entities left with
    none (they would be on the map without an entry), and renumber."""
    result = []
    for card in cards:
        services = [s for s in card['services'] if s['category'] in POSTER_CATEGORIES]
        if services:
            result.append({**card, 'services': services, 'number': len(result) + 1})
    return result


def markers(cards):
    """Minimal data the print map needs for each card."""
    return [
        {'n': c['number'], 'lat': c['lat'], 'lng': c['lng'], 'name': c['name'],
         'services': [s['category'] for s in c['services']]}
        for c in cards if c['lat'] is not None and c['lng'] is not None
    ]


def inside(bounds, lat, lng):
    south, west, north, east = bounds
    return lat is not None and lng is not None and south <= lat <= north and west <= lng <= east
