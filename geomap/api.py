"""Read-only JSON API that feeds the map.

The map never asks for every entity at once:

- ``/map/api/entities/?bbox=west,south,east,north`` returns only the entities
  inside the visible area, as light GeoJSON points (id, name, services), with
  a hard cap per request. ``truncated`` tells the client to zoom in.
- ``/map/api/entities/<id>/`` returns the full public card of one entity and
  is only requested when a marker is clicked.
- ``/map/api/entities/nearby/?lat=..&lng=..[&radius=metres]`` returns the
  entities around a point (searched address, chosen point or the user's
  location), sorted by distance: all within ``radius``, or the N closest.
- ``/map/api/search/?q=..`` matches entity names and geocodes the text as an
  address or place (see geocoding.py).

Contact person and e-mail are internal data and are never exposed here.
"""
import math
from collections import defaultdict

from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET

from entities.models import AVAILABLE_ACCESS, Access, Entity, Service, ServiceCategory
from entities.state import normalize_name

from .geocoding import GeocodingError, geocode

DEFAULT_LIMIT = 300
MAX_LIMIT = 500
CACHE_SECONDS = 60

NEARBY_DEFAULT_LIMIT = 10
NEARBY_MAX_LIMIT = 50
NEARBY_START_KM = 1.0
NEARBY_MAX_KM = 25.0
NEARBY_MIN_RADIUS_M = 100
NEARBY_MAX_RADIUS_M = 10_000
EARTH_RADIUS_M = 6_371_000

SEARCH_MIN_LENGTH = 2
SEARCH_MAX_LENGTH = 200
SEARCH_ENTITY_LIMIT = 5
GEOCODE_MIN_LENGTH = 3

PUBLIC_ENTITY_FIELDS = [
    'id', 'name', 'short_name', 'address', 'how_to_get_there', 'city', 'postal_code',
    'latitude', 'longitude', 'google_maps_url',
]
PUBLIC_SERVICE_FIELDS = [
    'referral_required', 'schedule', 'appointment', 'appointment_how', 'women_service',
    'women_schedule', 'pets', 'pets_schedule', 'observations', 'details',
]
CATEGORY_LABELS = dict(ServiceCategory.choices)

# Short access labels for the public map (the backoffice keeps the form's wording).
ACCESS_LABELS = {
    Access.DIRECT: 'Acceso directo',
    Access.REFERRAL: 'Requiere derivación',
    Access.YES: 'Disponible',  # Sections answered only "Sí" (Rest, Other)
}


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


def parse_point(request):
    try:
        lat, lng = float(request.GET['lat']), float(request.GET['lng'])
    except (KeyError, ValueError):
        raise BadRequest('lat and lng are required numbers.')
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise BadRequest('lat/lng out of range.')
    return lat, lng


def map_entities():
    """Entities that can appear on the map."""
    return Entity.objects.active().filter(latitude__isnull=False, longitude__isnull=False)


def with_services(queryset, services):
    """Keep entities offering ANY of the requested services."""
    if not services:
        return queryset
    return queryset.filter(
        services__category__in=services, services__access__in=AVAILABLE_ACCESS,
    ).distinct()


def available_services(entity_ids):
    """{entity_id: [category, ...]} with the services each entity offers."""
    available = defaultdict(list)
    for entity_id, category in (
        Service.objects.filter(entity_id__in=entity_ids, access__in=AVAILABLE_ACCESS)
        .order_by('category').values_list('entity_id', 'category')
    ):
        available[entity_id].append(category)
    return available


def haversine_m(lat1, lng1, lat2, lng2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


LIST_FIELDS = ['id', 'name', 'address', 'latitude', 'longitude']


def list_items(rows):
    """Rows (dicts with LIST_FIELDS) -> list items with their services."""
    services = available_services([r['id'] for r in rows])
    return [{**row, 'services': services[row['id']]} for row in rows]


@require_GET
def entity_list(request):
    try:
        west, south, east, north = parse_bbox(request.GET.get('bbox'))
        services = parse_services(request.GET.get('services'))
        limit = parse_limit(request.GET.get('limit'))
    except BadRequest as exc:
        return _json({'error': str(exc)}, status=400)

    queryset = with_services(map_entities().filter(
        latitude__gte=south, latitude__lte=north,
        longitude__gte=west, longitude__lte=east,
    ), services)

    # One extra row tells us whether the result was cut.
    rows = list(queryset.order_by('id').values('id', 'name', 'latitude', 'longitude')[:limit + 1])
    truncated = len(rows) > limit
    rows = rows[:limit]
    available = available_services([r['id'] for r in rows])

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


def parse_radius(value):
    """Radius in metres, or None when not given."""
    if not value:
        return None
    try:
        radius = int(value)
    except ValueError:
        raise BadRequest('radius must be an integer (metres).')
    if not NEARBY_MIN_RADIUS_M <= radius <= NEARBY_MAX_RADIUS_M:
        raise BadRequest(f'radius must be between {NEARBY_MIN_RADIUS_M} and {NEARBY_MAX_RADIUS_M} metres.')
    return radius


def _within(base, lat, lng, radius_m):
    """Entities of ``base`` within ``radius_m`` of the point, with distance_m."""
    radius_km = radius_m / 1000
    dlat = radius_km / 111.32
    dlng = radius_km / (111.32 * max(math.cos(math.radians(lat)), 0.01))
    rows = list(base.filter(
        latitude__gte=lat - dlat, latitude__lte=lat + dlat,
        longitude__gte=lng - dlng, longitude__lte=lng + dlng,
    ).values(*LIST_FIELDS))
    for row in rows:
        row['distance_m'] = round(haversine_m(lat, lng, row['latitude'], row['longitude']))
    # The box is only a pre-filter: keep what is inside the circle.
    return [r for r in rows if r['distance_m'] <= radius_m]


@require_GET
def entity_nearby(request):
    """Entities near a point, sorted by distance.

    - With ``radius`` (metres): every entity inside that circle (up to the limit).
    - Without it: the N closest ones, searching a circle that doubles in size
      (1 km, 2 km, ... up to 25 km) until it holds enough of them.
    """
    try:
        lat, lng = parse_point(request)
        services = parse_services(request.GET.get('services'))
        radius_m = parse_radius(request.GET.get('radius'))
        default = NEARBY_MAX_LIMIT if radius_m else NEARBY_DEFAULT_LIMIT
        limit = parse_limit(request.GET.get('limit')) if request.GET.get('limit') else default
        limit = min(limit, NEARBY_MAX_LIMIT)
    except BadRequest as exc:
        return _json({'error': str(exc)}, status=400)

    base = with_services(map_entities(), services)
    if radius_m:
        inside = _within(base, lat, lng, radius_m)
    else:
        radius_m = int(NEARBY_START_KM * 1000)
        while True:
            inside = _within(base, lat, lng, radius_m)
            if len(inside) >= limit or radius_m >= NEARBY_MAX_KM * 1000:
                break
            radius_m *= 2

    inside.sort(key=lambda r: r['distance_m'])
    return _json({
        'results': list_items(inside[:limit]),
        'radius_m': radius_m,
        'total': len(inside),
        'truncated': len(inside) > limit,
    })


@require_GET
def search(request):
    """One search box: entity names first, then addresses/places (geocoder)."""
    query = ' '.join(request.GET.get('q', '').split())
    if not SEARCH_MIN_LENGTH <= len(query) <= SEARCH_MAX_LENGTH:
        return _json({'error': f'q must have {SEARCH_MIN_LENGTH}-{SEARCH_MAX_LENGTH} characters.'}, status=400)

    normalized = normalize_name(query)
    rows = list(
        map_entities().filter(normalized_name__contains=normalized)
        .order_by('name').values(*LIST_FIELDS)[:SEARCH_ENTITY_LIMIT]
    ) if normalized else []

    places, geocoder_error = [], False
    if len(query) >= GEOCODE_MIN_LENGTH:
        try:
            places = geocode(query)
        except GeocodingError:
            geocoder_error = True

    response = _json({
        'entities': list_items(rows),
        'places': places,
        'geocoder_error': geocoder_error,
    })
    response['Cache-Control'] = 'private, max-age=300'
    return response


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
            'access_label': ACCESS_LABELS.get(service.access, service.get_access_display()),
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
