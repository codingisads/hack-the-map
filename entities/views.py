import secrets

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from .excel.importer import run_batch
from .forms import ImportExcelForm, PublicEntityUpdateForm
from .models import Entity, EntityUpdateRequest, ImportBatch, ServiceCategory
from .updates import (
    ENTITY_UPDATE_FIELDS,
    HEALTH_LOCATION_COUNT,
    HEALTH_LOCATION_FIELDS,
    SERVICE_DETAIL_FIELDS,
    SERVICE_UPDATE_FIELDS,
    snapshot_entity,
)


@login_required
def import_list(request):
    if request.method == 'POST':
        form = ImportExcelForm(request.POST, request.FILES)
        if form.is_valid():
            upload = form.cleaned_data['file']
            batch = ImportBatch.objects.create(
                file=upload, original_filename=upload.name, uploaded_by=request.user,
            )
            run_batch(batch)
            return redirect('entities:import_detail', pk=batch.pk)
    else:
        form = ImportExcelForm()

    return render(request, 'entities/import_list.html', {'form': form})


@login_required
def import_history(request):
    paginator = Paginator(ImportBatch.objects.select_related('uploaded_by'), 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'entities/import_history.html', {'page_obj': page_obj})


@login_required
def import_detail(request, pk):
    batch = get_object_or_404(ImportBatch, pk=pk)
    return render(request, 'entities/import_detail.html', {'batch': batch})


def public_update(request):
    initial = {}
    if request.method == 'GET':
        entity_id = request.GET.get('entity')
        entity = (
            Entity.objects.active().filter(pk=entity_id).first()
            if entity_id and entity_id.isdecimal()
            else None
        )
        if entity:
            snapshot = snapshot_entity(entity)
            token = secrets.token_urlsafe(32)
            request.session[f'entity_update_baseline_{token}'] = {
                'entity': entity.pk,
                'snapshot': snapshot,
            }
            initial.update({
                field: value
                for field, value in snapshot['entity'].items()
                if field not in ('contact_person', 'contact_email')
            })
            initial.update(entity=entity, baseline=token)
            for category, values in snapshot['services'].items():
                initial.update({
                    f'service_{category}_{field}': value
                    for field, value in values.items()
                    if field != 'details'
                })
                initial.update({
                    f'service_{category}_detail_{field}': value
                    for field, value in values['details'].items()
                    if field != 'locations'
                })
            locations = snapshot['services']['health']['details']['locations']
            for index, location in enumerate(locations):
                initial.update({
                    f'service_health_location_{index}_{field}': value
                    for field, value in location.items()
                })

    form = PublicEntityUpdateForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        entity = form.cleaned_data['entity']
        token = form.cleaned_data['baseline']
        baseline = request.session.pop(f'entity_update_baseline_{token}', None)
        if not baseline:
            form.add_error(None, 'El formulario ha caducado o no es válido. Vuelve a seleccionar la entidad.')
        elif baseline['entity'] != entity.pk:
            form.add_error('entity', 'Vuelve a seleccionar la entidad para cargar sus datos actuales.')
        else:
            original = baseline['snapshot']
            current_entity = snapshot_entity(entity)
            for field in ('contact_person', 'contact_email'):
                original['entity'][field] = current_entity['entity'][field]

            proposed_services = {}
            for category, _ in ServiceCategory.choices:
                details = dict(original['services'][category]['details'])
                for field in SERVICE_DETAIL_FIELDS[category]:
                    details[field] = form.cleaned_data[
                        f'service_{category}_detail_{field}'
                    ]
                if category == 'health':
                    details['locations'] = [
                        {
                            field: form.cleaned_data[
                                f'service_health_location_{index}_{field}'
                            ]
                            for field in HEALTH_LOCATION_FIELDS
                        }
                        for index in range(HEALTH_LOCATION_COUNT)
                    ]
                proposed_services[category] = {
                    **{
                        field: form.cleaned_data[f'service_{category}_{field}']
                        for field in SERVICE_UPDATE_FIELDS
                    },
                    'details': details,
                }

            proposed_entity = {
                field: form.cleaned_data[field]
                for field in ENTITY_UPDATE_FIELDS
            }
            if not form.cleaned_data['update_contact_details']:
                for field in ('contact_person', 'contact_email'):
                    proposed_entity[field] = original['entity'][field]

            EntityUpdateRequest.objects.create(
                entity=entity,
                submitter_name=form.cleaned_data['submitter_name'],
                submitter_email=form.cleaned_data['submitter_email'],
                original_data=original,
                proposed_data={'entity': proposed_entity, 'services': proposed_services},
            )
            return render(request, 'entities/update_submitted.html')

    service_sections = [
        {
            'category': category,
            'label': label,
            'fields': [
                form[f'service_{category}_{field}']
                for field in SERVICE_UPDATE_FIELDS
            ] + [
                form[f'service_{category}_detail_{field}']
                for field in SERVICE_DETAIL_FIELDS[category]
            ],
        }
        for category, label in ServiceCategory.choices
    ]
    return render(
        request,
        'entities/public_update.html',
        {
            'form': form,
            'entity_fields': [form[field] for field in ENTITY_UPDATE_FIELDS],
            'service_sections': service_sections,
            'health_locations': [
                {
                    'number': index + 1,
                    'fields': [
                        form[f'service_health_location_{index}_{field}']
                        for field in HEALTH_LOCATION_FIELDS
                    ],
                }
                for index in range(HEALTH_LOCATION_COUNT)
            ],
            'baseline': form['baseline'],
        },
    )
