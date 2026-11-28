from django import forms
from django.forms import inlineformset_factory

from entities.models import Entity, Service


class EntityForm(forms.ModelForm):
    class Meta:
        model = Entity
        fields = ('name', 'address')
        labels = {
            'name': 'Nombre',
            'address': 'Dirección',
        }
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'address': forms.TextInput(attrs={'class': 'form-control'}),
        }


class ServiceScheduleForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ('schedule',)
        labels = {'schedule': 'Horario'}
        widgets = {
            'schedule': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }


ServiceScheduleFormSet = inlineformset_factory(
    Entity,
    Service,
    form=ServiceScheduleForm,
    extra=0,
    can_delete=False,
)
