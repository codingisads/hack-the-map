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
        label='Fitxer Excel (.xlsx)',
        validators=[FileExtensionValidator(['xlsx'])],
        widget=forms.ClearableFileInput(attrs={'accept': '.xlsx', 'class': 'form-control'}),
    )


ENTITY_FIELD_LABELS = {
    'name': "Nom de l'entitat",
    'short_name': 'Nom abreujat',
    'program': "Si l'entitat és el SIS, SAIER o el CUESB, indica-ho",
    'address': 'Adreça',
    'how_to_get_there': 'Com arribar?',
    'city': 'Ciutat',
    'postal_code': 'Codi postal',
    'latitude': 'Latitud',
    'longitude': 'Longitud',
    'google_maps_url': 'Enllaç al Google Maps',
    'contact_person': 'Persona de contacte',
    'contact_email': 'Correu electrònic de la persona de contacte',
    'other_addresses': 'Altres adreces',
}

SERVICE_FIELD_LABELS = {
    'access': "S'ofereix aquest servei?",
    'referral_required': 'És obligatòria la derivació?',
    'schedule': 'Quins dies i horaris obriu?',
    'appointment': 'Cal demanar cita prèvia?',
    'appointment_how': 'Com es demana cita prèvia?',
    'women_service': 'Hi ha servei específic per a dones?',
    'women_schedule': 'Horari del servei específic per a dones',
    'pets': 'Es pot accedir amb animal de companyia?',
    'pets_schedule': 'Quins són els horaris per accedir amb animal?',
    'observations': 'Observacions',
}

SERVICE_DETAIL_LABELS = {
    'waiting_list': "Teniu llista d'espera?",
    'meals': 'Quins àpats oferiu?',
    'food_type': 'Quin tipus de menjar?',
    'take_away': 'El menjar és per emportar?',
    'service_types': 'Quin tipus de servei ofereixen?',
    'description': 'Descripció',
    'requirements': 'Requisits per accedir-hi',
    'consumption_room': 'Hi ha sala de venopunció?',
    'health_card_required': 'Cal tenir targeta sanitària?',
}

HEALTH_LOCATION_LABELS = {
    'address': 'Adreça',
    'how_to_get_there': 'Com arribar?',
    'latitude': 'Latitud',
    'longitude': 'Longitud',
    'google_maps_url': 'Enllaç al Google Maps',
    'schedule': 'Dies i horaris',
    'notes': 'Altres observacions',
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
        label='Vull actualitzar les dades de contacte',
        widget=forms.CheckboxInput(attrs={
            'class': 'form-check-input',
            'data-contact-toggle': True,
        }),
    )
    entity = forms.ModelChoiceField(
        queryset=Entity.objects.none(),
        label='Entitat registrada que vols actualitzar',
        empty_label='Selecciona la teva entitat',
        widget=forms.Select(attrs={'class': 'form-select', 'data-entity-select': True}),
    )
    submitter_name = forms.CharField(
        max_length=255,
        label="Indica'ns el nom de la persona que realitza la trucada",
        widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'name'}),
    )
    submitter_email = forms.EmailField(
        required=False,
        label='Correu electrònic (opcional)',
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
                        "Si hi ha algun servei que tingui lloc en una altra adreça a "
                        "l'esmentada anteriorment, apunta-la aquí"
                    )
                if field_name == 'contact_person':
                    field.help_text = "Si n'hi ha"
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
