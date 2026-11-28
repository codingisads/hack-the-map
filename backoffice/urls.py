from django.urls import path

from . import views

app_name = 'backoffice'

urlpatterns = [
    path('', views.entity_list, name='entity_list'),
    path('entidades/<int:pk>/', views.entity_edit, name='entity_edit'),
]
