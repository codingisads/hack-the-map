from django.shortcuts import render

from entities.models import ServiceCategory

# Barcelona
DEFAULT_CENTER = [41.3874, 2.1686]
DEFAULT_ZOOM = 13


def map_view(request):
    return render(request, 'geomap/map.html', {
        'categories': ServiceCategory.choices,
        'map_config': {'center': DEFAULT_CENTER, 'zoom': DEFAULT_ZOOM},
    })
