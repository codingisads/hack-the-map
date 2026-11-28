from django.shortcuts import render

from entities.models import ServiceCategory

# Barcelona
DEFAULT_CENTER = [41.3874, 2.1686]
DEFAULT_ZOOM = 13

# Anchor points of the search radius slider (metres, label)
RADIUS_STOPS = [(250, '250 m'), (500, '500 m'), (1000, '1 km'), (1500, '1,5 km'), (2000, '2 km')]
DEFAULT_RADIUS = 1000


def map_view(request):
    return render(request, 'geomap/map.html', {
        'categories': ServiceCategory.choices,
        'radius_stops': RADIUS_STOPS,
        'radius_max_index': len(RADIUS_STOPS) - 1,
        'radius_default_index': [value for value, _ in RADIUS_STOPS].index(DEFAULT_RADIUS),
        'radius_values': [value for value, _ in RADIUS_STOPS],
        'map_config': {'center': DEFAULT_CENTER, 'zoom': DEFAULT_ZOOM},
    })
