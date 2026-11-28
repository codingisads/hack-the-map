from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError
from django.forms import inlineformset_factory

from entities.models import Entity, Service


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
