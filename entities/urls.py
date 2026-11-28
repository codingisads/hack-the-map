from django.urls import path

from . import views

app_name = 'entities'

urlpatterns = [
    path('imports/', views.import_list, name='import_list'),
    path('imports/<int:pk>/', views.import_detail, name='import_detail'),
]
