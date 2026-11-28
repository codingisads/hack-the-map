from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError
from django.forms import BaseFormSet, formset_factory, inlineformset_factory

from entities.models import Entity, Service, ServiceCategory


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(label='Correo electrónico', max_length=254)

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ('username', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Usuario'
        self.fields['username'].widget.attrs.update({
            'class': 'form-control',
            'autocomplete': 'username',
            'autofocus': 'autofocus',
        })
        self.fields['email'].widget.attrs.update({
            'class': 'form-control',
            'autocomplete': 'email',
        })
        self.fields['password1'].label = 'Contraseña'
        self.fields['password1'].widget.attrs.update({
            'class': 'form-control',
            'autocomplete': 'new-password',
        })
        self.fields['password2'].label = 'Repetir contraseña'
        self.fields['password2'].widget.attrs.update({
            'class': 'form-control',
            'autocomplete': 'new-password',
        })


class EntityForm(forms.ModelForm):
    class Meta:
        model = Entity
        fields = (
            'name',
            'short_name',
            'program',
            'address',
            'in_printed_guide',
            'how_to_get_there',
            'city',
            'postal_code',
            'latitude',
            'longitude',
            'google_maps_url',
            'contact_person',
            'contact_email',
            'other_addresses',
        )
        labels = {
            'name': 'Nombre',
            'short_name': 'Nombre abreviado',
            'program': 'Programa',
            'address': 'Dirección',
            'how_to_get_there': 'Cómo llegar',
            'city': 'Ciudad',
            'postal_code': 'Código postal',
            'latitude': 'Latitud',
            'longitude': 'Longitud',
            'google_maps_url': 'Enlace a Google Maps',
            'contact_person': 'Persona de contacto',
            'contact_email': 'Correo electrónico',
            'other_addresses': 'Otras direcciones',
            'in_printed_guide': 'Sale en la guía impresa',
        }
        help_texts = {
            'in_printed_guide': 'El póster impreso no cabe con todas las entidades: solo incluye las marcadas.',
        }
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'short_name': forms.TextInput(attrs={'class': 'form-control'}),
            'program': forms.Select(attrs={'class': 'form-select'}),
            'address': forms.TextInput(attrs={'class': 'form-control'}),
            'how_to_get_there': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'city': forms.TextInput(attrs={'class': 'form-control'}),
            'postal_code': forms.TextInput(attrs={'class': 'form-control'}),
            'latitude': forms.NumberInput(attrs={'class': 'form-control'}),
            'longitude': forms.NumberInput(attrs={'class': 'form-control'}),
            'google_maps_url': forms.URLInput(attrs={'class': 'form-control'}),
            'contact_person': forms.TextInput(attrs={'class': 'form-control'}),
            'contact_email': forms.EmailInput(attrs={'class': 'form-control'}),
            'other_addresses': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'in_printed_guide': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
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

SERVICE_SCHEDULE_COUNT = len(ServiceCategory.choices)


class EntityServiceScheduleBaseFormSet(BaseFormSet):
    def clean(self):
        super().clean()
        if len(self.forms) != SERVICE_SCHEDULE_COUNT:
            raise ValidationError('El formulario debe incluir todas las categorías de horarios.')


EntityServiceScheduleFormSet = formset_factory(
    ServiceScheduleForm,
    formset=EntityServiceScheduleBaseFormSet,
    extra=SERVICE_SCHEDULE_COUNT,
    max_num=SERVICE_SCHEDULE_COUNT,
    validate_max=True,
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
