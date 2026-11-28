from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404, redirect, render

from entities.models import Entity, EntityEvent

from .forms import EntityForm, RegistrationForm, ServiceScheduleFormSet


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
                form.save()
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
