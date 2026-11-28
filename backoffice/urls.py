from django.urls import path

from . import views

app_name = 'backoffice'

urlpatterns = [
    path('', views.entity_list, name='entity_list'),
    path('entidades/nueva/', views.entity_create, name='entity_create'),
    path('actualizaciones/', views.entity_update_list, name='entity_update_list'),
    path(
        'actualizaciones/historial/',
        views.entity_update_list,
        {'history': True},
        name='entity_update_history',
    ),
    path(
        'actualizaciones/<int:pk>/',
        views.entity_update_review,
        name='entity_update_review',
    ),
    path('entidades/<int:pk>/', views.entity_edit, name='entity_edit'),
]
