from django.urls import path

from . import api, views

app_name = 'geomap'

urlpatterns = [
    path('', views.map_view, name='map'),
    path('api/entities/', api.entity_list, name='api_entity_list'),
    path('api/entities/nearby/', api.entity_nearby, name='api_entity_nearby'),
    path('api/entities/<int:pk>/', api.entity_detail, name='api_entity_detail'),
    path('api/search/', api.search, name='api_search'),
    path('api/categories/', api.categories, name='api_categories'),
]
