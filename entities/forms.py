from django import forms
from django.core.validators import FileExtensionValidator


class ImportExcelForm(forms.Form):
    file = forms.FileField(
        label='Fitxer Excel (.xlsx)',
        validators=[FileExtensionValidator(['xlsx'])],
        widget=forms.ClearableFileInput(attrs={'accept': '.xlsx', 'class': 'form-control'}),
    )
