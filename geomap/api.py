"""Read-only JSON API that feeds the map.

The map never asks for every entity at once:

- ``/map/api/entities/?bbox=west,south,east,north`` returns only the entities
  inside the visible area, as light GeoJSON points (id, name, services), with
  a hard cap per request. ``truncated`` tells the client to zoom in.
- ``/map/api/entities/<id>/`` returns the full public card of one entity and
  is only requested when a marker is clicked.

Contact person and e-mail are internal data and are never exposed here.
"""
from collections import defaultdict

from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET

from entities.models import AVAILABLE_ACCESS, Entity, Service, ServiceCategory

DEFAULT_LIMIT = 300
MAX_LIMIT = 500
CACHE_SECONDS = 60

PUBLIC_ENTITY_FIELDS = [
    'id', 'name', 'short_name', 'address', 'how_to_get_there', 'city', 'postal_code',
    'latitude', 'longitude', 'google_maps_url',
]
PUBLIC_SERVICE_FIELDS = [
    'referral_required', 'schedule', 'appointment', 'appointment_how', 'women_service',
    'women_schedule', 'pets', 'pets_schedule', 'observations', 'details',
]
CATEGORY_LABELS = dict(ServiceCategory.choices)


class BadRequest(ValueError):
    pass


def _json(data, status=200):
    response = JsonResponse(data, status=status, json_dumps_params={'ensure_ascii': False})
    if status == 200:
        response['Cache-Control'] = f'public, max-age={CACHE_SECONDS}'
    return response


def parse_bbox(value):
    try:
        west, south, east, north = (float(part) for part in (value or '').split(','))
    except ValueError:
        raise BadRequest('bbox must be "west,south,east,north" in degrees.')
    if not (-180 <= west <= 180 and -180 <= east <= 180 and -90 <= south <= north <= 90):
        raise BadRequest('bbox out of range.')
    if west > east:
        raise BadRequest('bbox crossing the antimeridian is not supported.')
    return west, south, east, north


def parse_services(value):
    services = [s for s in (value or '').split(',') if s]
    unknown = set(services) - set(CATEGORY_LABELS)
    if unknown:
        raise BadRequest(f'Unknown services: {", ".join(sorted(unknown))}.')
    return services


def parse_limit(value):
    if not value:
        return DEFAULT_LIMIT
    try:
        limit = int(value)
    except ValueError:
        raise BadRequest('limit must be an integer.')
    return max(1, min(limit, MAX_LIMIT))


def map_entities():
    """Entities that can appear on the map."""
    return Entity.objects.active().filter(latitude__isnull=False, longitude__isnull=False)


@require_GET
def entity_list(request):
    try:
        west, south, east, north = parse_bbox(request.GET.get('bbox'))
        services = parse_services(request.GET.get('services'))
        limit = parse_limit(request.GET.get('limit'))
    except BadRequest as exc:
        return _json({'error': str(exc)}, status=400)

    queryset = map_entities().filter(
        latitude__gte=south, latitude__lte=north,
        longitude__gte=west, longitude__lte=east,
    )
    if services:
        # Entities offering ANY of the requested services.
        queryset = queryset.filter(
            services__category__in=services, services__access__in=AVAILABLE_ACCESS,
        ).distinct()

    # One extra row tells us whether the result was cut.
    rows = list(queryset.order_by('id').values('id', 'name', 'latitude', 'longitude')[:limit + 1])
    truncated = len(rows) > limit
    rows = rows[:limit]

    available = defaultdict(list)
    for entity_id, category in (
        Service.objects.filter(entity_id__in=[r['id'] for r in rows], access__in=AVAILABLE_ACCESS)
        .order_by('category').values_list('entity_id', 'category')
    ):
        available[entity_id].append(category)

    features = [
        {
            'type': 'Feature',
            'id': row['id'],
            'geometry': {'type': 'Point', 'coordinates': [row['longitude'], row['latitude']]},
            'properties': {'id': row['id'], 'name': row['name'], 'services': available[row['id']]},
        }
        for row in rows
    ]
    return _json({
        'type': 'FeatureCollection',
        'features': features,
        'truncated': truncated,
        'limit': limit,
    })


@require_GET
def entity_detail(request, pk):
    entity = map_entities().filter(pk=pk).first()
    if entity is None:
        raise Http404
    services = [
        {
            'category': service.category,
            'label': CATEGORY_LABELS[service.category],
            'access': service.access,
            'access_label': service.get_access_display(),
            **{field: getattr(service, field) for field in PUBLIC_SERVICE_FIELDS},
        }
        for service in entity.services.filter(access__in=AVAILABLE_ACCESS).order_by('category')
    ]
    data = {field: getattr(entity, field) for field in PUBLIC_ENTITY_FIELDS}
    data['services'] = services
    data['updated_at'] = entity.last_submission_at.isoformat() if entity.last_submission_at else None
    return _json(data)


@require_GET
def categories(request):
    return _json({'categories': [{'id': key, 'label': label} for key, label in ServiceCategory.choices]})
