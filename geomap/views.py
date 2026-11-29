from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.utils import timezone

from entities.models import ServiceCategory

from . import printing
from .api import (
    BadRequest, _within, map_entities, parse_bbox, parse_point, parse_radius, parse_services,
    with_services,
)

# Barcelona
DEFAULT_CENTER = [41.3874, 2.1686]
DEFAULT_ZOOM = 13

# Anchor points of the search radius slider (metres, label)
RADIUS_STOPS = [(250, '250 m'), (500, '500 m'), (1000, '1 km'), (1500, '1,5 km'), (2000, '2 km')]
DEFAULT_RADIUS = 1000

# Printing
SELECTION_MAX = 50          # entities on the selection sheet
# Page size of both printables (landscape), in millimetres.
PRINT_PAGE = {'width': '415.905', 'height': '352.35', 'label': '41,6 × 35,2 cm'}
CATEGORY_LABELS = dict(ServiceCategory.choices)


def map_view(request):
    return render(request, 'geomap/map.html', {
        'categories': ServiceCategory.choices,
        'radius_stops': RADIUS_STOPS,
        'radius_max_index': len(RADIUS_STOPS) - 1,
        'radius_default_index': [value for value, _ in RADIUS_STOPS].index(DEFAULT_RADIUS),
        'radius_values': [value for value, _ in RADIUS_STOPS],
        'map_config': {'center': DEFAULT_CENTER, 'zoom': DEFAULT_ZOOM},
    })


def _radius_label(meters):
    return f'{meters} m' if meters < 1000 else f'{meters / 1000:g} km'.replace('.', ',')


def print_selection(request):
    """Printable sheet of what the user selected on the map.

    Either a point + radius (``lat``, ``lng``, ``radius``, ``label``) or the
    visible area (``bbox``), optionally filtered by ``services``.
    """
    try:
        services = parse_services(request.GET.get('services'))
        if 'lat' in request.GET:
            lat, lng = parse_point(request)
            radius = parse_radius(request.GET.get('radius')) or DEFAULT_RADIUS
            label = ' '.join(request.GET.get('label', '').split())[:120] or 'el punto elegido'
            rows = _within(with_services(map_entities(), services), lat, lng, radius)
            rows.sort(key=lambda row: row['distance_m'])
            point = {'lat': lat, 'lng': lng, 'radius': radius}
            place = f'del {label[3:]}' if label.startswith('el ') else f'de {label}'  # "del punto elegido"
            title = f'Recursos a menos de {_radius_label(radius)} {place}'
            bounds = None
        elif 'bbox' in request.GET:
            west, south, east, north = parse_bbox(request.GET['bbox'])
            rows = list(with_services(map_entities().filter(
                latitude__gte=south, latitude__lte=north, longitude__gte=west, longitude__lte=east,
            ), services).order_by('name').values('id'))
            point = None
            title = 'Recursos de la zona seleccionada'
            bounds = [south, west, north, east]
        else:
            raise BadRequest('Indica un punto (lat, lng) o una zona (bbox).')
    except BadRequest as exc:
        return HttpResponseBadRequest(str(exc))

    total = len(rows)
    rows = rows[:SELECTION_MAX]
    cards = printing.build_cards([r['id'] for r in rows], {r['id']: r.get('distance_m') for r in rows})
    return render(request, 'geomap/print_selection.html', {
        'title': title,
        'services_label': ', '.join(CATEGORY_LABELS[s] for s in services) or 'Todos los servicios',
        'cards': cards,
        'total': total,
        'truncated': total > SELECTION_MAX,
        'has_point': point is not None,
        'page': PRINT_PAGE,
        'generated_at': timezone.localtime(),
        'print_config': {
            'markers': printing.markers(cards),
            'point': point,
            'bounds': bounds,
        },
    })


def print_poster(request):
    """Printable poster: the whole map (front) and every entity in detail (back)."""
    # Only the entities the team marked for the printed guide (not all fit).
    rows = list(map_entities().filter(in_printed_guide=True).values('id', 'name', 'postal_code'))
    # Numbers follow postcodes, so nearby entities get nearby numbers.
    rows.sort(key=lambda r: (r['postal_code'] or '99999', r['name'].lower()))
    cards = printing.poster_cards(printing.build_cards([r['id'] for r in rows]))

    for card in cards:
        card['outside_map'] = not printing.inside(printing.POSTER_BOUNDS, card['lat'], card['lng'])
    on_map = [m for m in printing.markers(cards) if printing.inside(printing.POSTER_BOUNDS, m['lat'], m['lng'])]
    # Frame the map on the entities themselves (a little margin), not on the
    # whole municipality: the city gets bigger and the labels have more room.
    lats, lngs = [m['lat'] for m in on_map], [m['lng'] for m in on_map]
    bounds = (min(lats) - 0.004, min(lngs) - 0.006, max(lats) + 0.004, max(lngs) + 0.006) if on_map else printing.POSTER_BOUNDS

    return render(request, 'geomap/print_poster.html', {
        'sections': printing.sections(cards),
        'page': PRINT_PAGE,
        'categories': [(value, CATEGORY_LABELS[value]) for value in printing.POSTER_CATEGORIES],
        'generated_at': timezone.localtime(),
        'map_url': request.build_absolute_uri('/map/'),
        'marked_count': len(rows),
        'print_config': {
            'bounds': bounds,
            'markers': on_map,
        },
    })
