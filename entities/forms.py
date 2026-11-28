from django import forms
from django.core.validators import FileExtensionValidator

from .models import Entity, Service, ServiceCategory
from .updates import (
    ENTITY_UPDATE_FIELDS,
    HEALTH_LOCATION_COUNT,
    HEALTH_LOCATION_FIELDS,
    SERVICE_DETAIL_FIELDS,
    SERVICE_UPDATE_FIELDS,
)

class ImportExcelForm(forms.Form):
    file = forms.FileField(
        label='Archivo Excel (.xlsx)',
        validators=[FileExtensionValidator(['xlsx'])],
        widget=forms.ClearableFileInput(attrs={'accept': '.xlsx', 'class': 'form-control'}),
    )


ENTITY_FIELD_LABELS = {
    'name': 'Nombre de la entidad',
    'short_name': 'Nombre abreviado',
    'program': 'Si la entidad es SIS, SAIER o CUESB, indícalo',
    'address': 'Dirección',
    'how_to_get_there': '¿Cómo llegar?',
    'city': 'Ciudad',
    'postal_code': 'Código postal',
    'latitude': 'Latitud',
    'longitude': 'Longitud',
    'google_maps_url': 'Enlace a Google Maps',
    'contact_person': 'Persona de contacto',
    'contact_email': 'Correo electrónico de la persona de contacto',
    'other_addresses': 'Otras direcciones',
}

SERVICE_FIELD_LABELS = {
    'access': '¿Se ofrece este servicio?',
    'referral_required': '¿Es obligatoria la derivación?',
    'schedule': '¿Qué días y en qué horario está abierto?',
    'appointment': '¿Es necesario pedir cita previa?',
    'appointment_how': '¿Cómo se pide cita previa?',
    'women_service': '¿Hay un servicio específico para mujeres?',
    'women_schedule': 'Horario del servicio específico para mujeres',
    'pets': '¿Se puede acceder con animales de compañía?',
    'pets_schedule': 'Horario de acceso con animales',
    'observations': 'Observaciones',
}

SERVICE_DETAIL_LABELS = {
    'waiting_list': '¿Tenéis lista de espera?',
    'meals': '¿Qué comidas ofrecéis?',
    'food_type': '¿Qué tipo de comida?',
    'take_away': '¿La comida es para llevar?',
    'service_types': '¿Qué tipo de servicios ofrecéis?',
    'description': 'Descripción',
    'requirements': 'Requisitos de acceso',
    'consumption_room': '¿Hay una sala de consumo supervisado?',
    'health_card_required': '¿Es necesaria la tarjeta sanitaria?',
}

HEALTH_LOCATION_LABELS = {
    'address': 'Dirección',
    'how_to_get_there': '¿Cómo llegar?',
    'latitude': 'Latitud',
    'longitude': 'Longitud',
    'google_maps_url': 'Enlace a Google Maps',
    'schedule': 'Días y horarios',
    'notes': 'Otras observaciones',
}

TEXTAREA_FIELDS = {
    'how_to_get_there',
    'other_addresses',
    'referral_required',
    'schedule',
    'appointment',
    'appointment_how',
    'women_service',
    'women_schedule',
    'pets',
    'pets_schedule',
    'observations',
}


class PublicEntityUpdateForm(forms.Form):
    baseline = forms.CharField(required=False, widget=forms.HiddenInput)
    update_contact_details = forms.BooleanField(
        required=False,
        label='Quiero actualizar los datos de contacto',
        widget=forms.CheckboxInput(attrs={
            'class': 'form-check-input',
            'data-contact-toggle': True,
        }),
    )
    entity = forms.ModelChoiceField(
        queryset=Entity.objects.none(),
        label='Entidad registrada que quieres actualizar',
        empty_label='Selecciona tu entidad',
        widget=forms.Select(attrs={'class': 'form-select', 'data-entity-select': True}),
    )
    submitter_name = forms.CharField(
        max_length=255,
        label='Indica el nombre de la persona que realiza la llamada',
        widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'name'}),
    )
    submitter_email = forms.EmailField(
        required=False,
        label='Correo electrónico (opcional)',
        widget=forms.EmailInput(attrs={'class': 'form-control', 'autocomplete': 'email'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['entity'].queryset = Entity.objects.active().order_by('name')
        order = ['baseline', 'update_contact_details', 'entity', 'submitter_name', 'submitter_email']

        for field_name in ENTITY_UPDATE_FIELDS:
            if field_name == 'program':
                field = forms.ChoiceField(
                    required=False,
                    choices=Entity.Program.choices,
                    label=ENTITY_FIELD_LABELS[field_name],
                    widget=forms.RadioSelect,
                )
            elif field_name in ('latitude', 'longitude'):
                minimum, maximum = (-90, 90) if field_name == 'latitude' else (-180, 180)
                field = forms.FloatField(
                    required=False, min_value=minimum, max_value=maximum,
                    label=ENTITY_FIELD_LABELS[field_name],
                )
            else:
                field = Entity._meta.get_field(field_name).formfield(
                    required=field_name == 'name'
                )
                field.label = ENTITY_FIELD_LABELS[field_name]
                field.widget.attrs['class'] = 'form-control'
                if field_name in TEXTAREA_FIELDS:
                    field.widget = forms.Textarea(attrs={'class': 'form-control', 'rows': 3})
                if field_name == 'other_addresses':
                    field.widget.attrs['placeholder'] = (
                        'Si algún servicio se presta en una dirección distinta a la '
                        'indicada anteriormente, escríbela aquí'
                    )
                if field_name == 'contact_person':
                    field.help_text = 'Si la hay'
            if field_name != 'program':
                field.widget.attrs['class'] = 'form-control'
            self.fields[field_name] = field
            order.append(field_name)

        for category, _ in ServiceCategory.choices:
            for field_name in SERVICE_UPDATE_FIELDS:
                key = f'service_{category}_{field_name}'
                field = Service._meta.get_field(field_name).formfield(required=False)
                field.label = SERVICE_FIELD_LABELS[field_name]
                field.widget.attrs['class'] = (
                    'form-select' if field_name == 'access' else 'form-control'
                )
                if field_name in TEXTAREA_FIELDS:
                    field.widget = forms.Textarea(attrs={'class': 'form-control', 'rows': 3})
                self.fields[key] = field
                order.append(key)

            for detail_name in SERVICE_DETAIL_FIELDS[category]:
                key = f'service_{category}_detail_{detail_name}'
                self.fields[key] = forms.CharField(
                    required=False,
                    label=SERVICE_DETAIL_LABELS[detail_name],
                    widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
                )
                order.append(key)

        for index in range(HEALTH_LOCATION_COUNT):
            for field_name in HEALTH_LOCATION_FIELDS:
                key = f'service_health_location_{index}_{field_name}'
                label = HEALTH_LOCATION_LABELS[field_name]
                if field_name in ('latitude', 'longitude'):
                    minimum, maximum = (-90, 90) if field_name == 'latitude' else (-180, 180)
                    field = forms.FloatField(
                        required=False, min_value=minimum, max_value=maximum, label=label
                    )
                elif field_name == 'google_maps_url':
                    field = forms.URLField(required=False, label=label)
                else:
                    field = forms.CharField(required=False, label=label)
                    if field_name in ('how_to_get_there', 'notes'):
                        field.widget = forms.Textarea(attrs={'rows': 2})
                field.widget.attrs['class'] = 'form-control'
                self.fields[key] = field
                order.append(key)

        self.order = order
