from django.urls import path

from . import views

app_name = 'entities'

urlpatterns = [
    path('imports/', views.import_list, name='import_list'),
    path('imports/history/', views.import_history, name='import_history'),
    path('imports/<int:pk>/', views.import_detail, name='import_detail'),
]
