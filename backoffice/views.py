from django.contrib import messages
from django.contrib.auth import login
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from entities.forms import (
    ENTITY_FIELD_LABELS,
    HEALTH_LOCATION_LABELS,
    SERVICE_DETAIL_LABELS,
    SERVICE_FIELD_LABELS,
)
from entities.models import (
    Access,
    Entity,
    EntityEvent,
    EntityUpdateRequest,
    Service,
    ServiceCategory,
)
from entities.state import normalize_name
from entities.updates import UpdateConflict, approve_update_request, request_changes

from .forms import (
    EntityForm,
    EntityServiceScheduleFormSet,
    EntityUpdateReviewForm,
    RegistrationForm,
    ServiceScheduleFormSet,
)


def register(request):
    if request.user.is_authenticated:
        return redirect('backoffice:entity_list')

    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('backoffice:entity_list')
    else:
        form = RegistrationForm()

    return render(request, 'registration/register.html', {'form': form})


def _display_update_value(value, field):
    if field == 'program':
        return dict(Entity.Program.choices).get(value, value or '—')
    if field.endswith('.access'):
        return dict(Access.choices).get(value, value or '—')
    if field.endswith('.details.locations'):
        return '\n'.join(
            f'Ubicación {index + 1}: ' + ', '.join(
                f'{HEALTH_LOCATION_LABELS[key]}: {item}'
                for key, item in location.items()
                if item not in ('', None)
            )
            for index, location in enumerate(value)
            if any(item not in ('', None) for item in location.values())
        ) or '—'
    return str(value) if value not in ('', None) else '—'


@login_required
def entity_list(request):
    query = request.GET.get('q', '').strip()
    sort_fields = {'name': 'name', 'address': 'address', 'city': 'city'}
    sort = request.GET.get('sort', 'name')
    if sort not in sort_fields:
        sort = 'name'
    direction = request.GET.get('direction', 'asc').lower()
    if direction not in {'asc', 'desc'}:
        direction = 'asc'

    entities = Entity.objects.active()
    if query:
        entities = entities.filter(
            Q(name__icontains=query)
            | Q(address__icontains=query)
            | Q(city__icontains=query)
        )
    ordering = Lower(sort_fields[sort])
    if direction == 'desc':
        ordering = ordering.desc()
    page_obj = Paginator(entities.order_by(ordering, 'pk'), 30).get_page(
        request.GET.get('page')
    )
    return render(
        request,
        'backoffice/entity_list.html',
        {
            'page_obj': page_obj,
            'query': query,
            'sort': sort,
            'direction': direction,
        },
    )


@login_required
def entity_edit(request, pk):
    entity = get_object_or_404(Entity.objects.active(), pk=pk)
    old_name = entity.name
    old_address = entity.address
    old_in_printed_guide = entity.in_printed_guide
    old_schedules = {
        service.pk: (service.category, service.schedule)
        for service in entity.services.all()
    }

    if request.method == 'POST' and request.POST.get('action') == 'delete':
        with transaction.atomic():
            entity.soft_delete(user=request.user)
        messages.success(request, 'La entidad se ha eliminado del listado.')
        return redirect('backoffice:entity_list')

    if request.method == 'POST':
        form = EntityForm(request.POST, instance=entity)
        formset = ServiceScheduleFormSet(
            request.POST, instance=entity, queryset=entity.services.order_by('category')
        )
        if form.is_valid() and formset.is_valid():
            changes = []
            for field, old_value, new_value in (
                ('name', old_name, form.cleaned_data['name']),
                ('address', old_address, form.cleaned_data['address']),
                ('in_printed_guide', old_in_printed_guide, form.cleaned_data['in_printed_guide']),
            ):
                if old_value != new_value:
                    changes.append({'field': field, 'old': old_value, 'new': new_value})

            for service_form in formset.forms:
                service = service_form.instance
                if service.pk and 'schedule' in service_form.cleaned_data:
                    category, old_schedule = old_schedules[service.pk]
                    new_schedule = service_form.cleaned_data['schedule']
                    if old_schedule != new_schedule:
                        changes.append({
                            'field': f'services.{category}.schedule',
                            'old': old_schedule,
                            'new': new_schedule,
                        })

            with transaction.atomic():
                entity = form.save(commit=False)
                entity.normalized_name = normalize_name(entity.name)
                entity.save()
                formset.save()
                if changes:
                    EntityEvent.objects.create(
                        entity=entity,
                        action=EntityEvent.Action.UPDATED,
                        source=EntityEvent.Source.MANUAL,
                        user=request.user,
                        changes=changes,
                    )

            messages.success(request, 'Los datos de la entidad se han guardado.')
            return redirect('backoffice:entity_edit', pk=entity.pk)
    else:
        form = EntityForm(instance=entity)
        formset = ServiceScheduleFormSet(
            instance=entity, queryset=entity.services.order_by('category')
        )

    return render(
        request,
        'backoffice/entity_edit.html',
        {'entity': entity, 'form': form, 'formset': formset},
    )


@login_required
def entity_create(request):
    categories = list(ServiceCategory.choices)
    if request.method == 'POST':
        form = EntityForm(request.POST)
        schedule_formset = EntityServiceScheduleFormSet(
            request.POST, prefix='schedules'
        )
        if form.is_valid() and schedule_formset.is_valid():
            with transaction.atomic():
                entity = form.save(commit=False)
                entity.normalized_name = normalize_name(entity.name)
                entity.save()
                for (category, _), schedule_form in zip(
                    categories, schedule_formset.forms
                ):
                    schedule = schedule_form.cleaned_data.get('schedule', '').strip()
                    if schedule:
                        Service.objects.create(
                            entity=entity,
                            category=category,
                            schedule=schedule,
                        )
                EntityEvent.objects.create(
                    entity=entity,
                    action=EntityEvent.Action.CREATED,
                    source=EntityEvent.Source.MANUAL,
                    user=request.user,
                )
            messages.success(request, 'La nueva entidad se ha creado.')
            return redirect('backoffice:entity_edit', pk=entity.pk)
    else:
        form = EntityForm()
        schedule_formset = EntityServiceScheduleFormSet(prefix='schedules')

    return render(
        request,
        'backoffice/entity_edit.html',
        {
            'entity': None,
            'form': form,
            'formset': None,
            'schedule_sections': [
                {'label': label, 'form': service_form}
                for (_, label), service_form in zip(
                    categories, schedule_formset.forms
                )
            ],
            'schedule_formset': schedule_formset,
            'is_create': True,
        },
    )


@staff_member_required(login_url='login')
def entity_update_list(request, history=False):
    updates = EntityUpdateRequest.objects.select_related('entity', 'reviewed_by')
    if not history:
        updates = updates.filter(status=EntityUpdateRequest.Status.PENDING)
        title = 'Actualizaciones pendientes'
    else:
        title = 'Historial de actualizaciones'
    page_obj = Paginator(updates, 30).get_page(request.GET.get('page'))
    return render(
        request,
        'backoffice/entity_update_list.html',
        {'page_obj': page_obj, 'title': title, 'history': history},
    )


@staff_member_required(login_url='login')
def entity_update_review(request, pk):
    update = get_object_or_404(
        EntityUpdateRequest.objects.select_related('entity', 'reviewed_by'),
        pk=pk,
    )
    form = EntityUpdateReviewForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        if update.status != EntityUpdateRequest.Status.PENDING:
            messages.error(request, 'Esta propuesta ya se ha revisado.')
            return redirect('backoffice:entity_update_review', pk=update.pk)

        note = form.cleaned_data['note'].strip()
        if form.cleaned_data['action'] == 'approve':
            try:
                applied = approve_update_request(update, request.user, note)
            except UpdateConflict as exc:
                messages.error(
                    request,
                    'No se puede aprobar porque estos datos cambiaron desde el envío: '
                    + ', '.join(exc.fields),
                )
                return redirect('backoffice:entity_update_review', pk=update.pk)
            if applied:
                messages.success(request, 'Propuesta aprobada y cambios aplicados.')
            else:
                messages.error(request, 'Esta propuesta ya se ha revisado.')
        else:
            with transaction.atomic():
                locked = EntityUpdateRequest.objects.select_for_update().get(pk=update.pk)
                if locked.status != EntityUpdateRequest.Status.PENDING:
                    messages.error(request, 'Esta propuesta ya se ha revisado.')
                    return redirect('backoffice:entity_update_review', pk=update.pk)
                locked.status = EntityUpdateRequest.Status.REJECTED
                locked.reviewed_by = request.user
                locked.reviewed_at = timezone.now()
                locked.review_note = note
                locked.save(
                    update_fields=['status', 'reviewed_by', 'reviewed_at', 'review_note']
                )
            messages.success(request, 'Propuesta rechazada y guardada en el histórico.')
        return redirect('backoffice:entity_update_review', pk=update.pk)

    changes = request_changes(update)
    service_labels = dict(ServiceCategory.choices)
    for change in changes:
        parts = change['field'].split('.')
        if parts[0] == 'services':
            category_label = service_labels[parts[1]]
            if len(parts) > 3 and parts[2] == 'details':
                detail_label = (
                    'Ubicaciones de salud'
                    if parts[3] == 'locations'
                    else SERVICE_DETAIL_LABELS.get(
                        parts[3], parts[3].replace('_', ' ').capitalize()
                    )
                )
                change['label'] = f'{category_label} · {detail_label}'
            else:
                change['label'] = (
                    f'{category_label} · '
                    f'{SERVICE_FIELD_LABELS.get(parts[2], parts[2].replace("_", " ").capitalize())}'
                )
        else:
            change['label'] = ENTITY_FIELD_LABELS.get(
                parts[0], parts[0].replace('_', ' ').capitalize()
            )
        change['old_display'] = _display_update_value(change['old'], change['field'])
        change['new_display'] = _display_update_value(change['new'], change['field'])
    return render(
        request,
        'backoffice/entity_update_review.html',
        {'update': update, 'changes': changes, 'form': form},
    )
