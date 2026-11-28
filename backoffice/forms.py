from django import forms
from django.core.exceptions import ValidationError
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


class EntityUpdateReviewForm(forms.Form):
    action = forms.ChoiceField(
        choices=(('approve', 'Aprobar y aplicar cambios'), ('reject', 'Rechazar')),
        label='Decisión',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    note = forms.CharField(
        required=False,
        label='Nota de revisión',
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
    )

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('action') == 'reject' and not cleaned_data.get('note', '').strip():
            raise ValidationError('Indica el motivo del rechazo.')
        return cleaned_data
