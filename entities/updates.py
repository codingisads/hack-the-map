from django.db import transaction
from django.utils import timezone

from .excel.columns import SERVICES as EXCEL_SERVICE_COLUMNS
from .models import Entity, EntityEvent, EntityUpdateRequest, Service, ServiceCategory
from .state import normalize_name


ENTITY_UPDATE_FIELDS = (
    'name',
    'short_name',
    'program',
    'address',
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

SERVICE_UPDATE_FIELDS = (
    'access',
    'referral_required',
    'schedule',
    'appointment',
    'appointment_how',
    'women_service',
    'women_schedule',
    'pets',
    'pets_schedule',
    'observations',
)

SERVICE_DETAIL_FIELDS = {
    category: tuple(
        name.removeprefix('details.')
        for name in EXCEL_SERVICE_COLUMNS[category]
        if name.startswith('details.')
    )
    for category, _ in ServiceCategory.choices
}

HEALTH_LOCATION_FIELDS = (
    'address',
    'how_to_get_there',
    'latitude',
    'longitude',
    'google_maps_url',
    'schedule',
    'notes',
)
HEALTH_LOCATION_COUNT = 6


def snapshot_entity(entity):
    services = {
        service.category: service
        for service in entity.services.all()
    }
    service_data = {}
    for category, _ in ServiceCategory.choices:
        service = services.get(category)
        details = dict(service.details or {}) if service else {}
        for field in SERVICE_DETAIL_FIELDS[category]:
            details.setdefault(field, '')
        if category == 'health':
            locations = details.get('locations') or []
            details['locations'] = [
                {
                    field: location.get(field)
                    if field in ('latitude', 'longitude')
                    else location.get(field, '')
                    for field in HEALTH_LOCATION_FIELDS
                }
                for location in locations[:HEALTH_LOCATION_COUNT]
            ]
            details['locations'].extend(
                {
                    field: None if field in ('latitude', 'longitude') else ''
                    for field in HEALTH_LOCATION_FIELDS
                }
                for _ in range(HEALTH_LOCATION_COUNT - len(details['locations']))
            )
        service_data[category] = {
            field: getattr(service, field) if service else ''
            for field in SERVICE_UPDATE_FIELDS
        }
        service_data[category]['details'] = details

    return {
        'entity': {
            field: (
                getattr(entity, field)
                if field in ('latitude', 'longitude')
                else getattr(entity, field) or ''
            )
            for field in ENTITY_UPDATE_FIELDS
        },
        'services': service_data,
    }


def request_changes(update_request):
    original = update_request.original_data
    proposed = update_request.proposed_data
    changes = []

    for field in ENTITY_UPDATE_FIELDS:
        old, new = original['entity'][field], proposed['entity'][field]
        if old != new:
            changes.append({'field': field, 'old': old, 'new': new})

    for category, _ in ServiceCategory.choices:
        for field in SERVICE_UPDATE_FIELDS:
            old = original['services'][category][field]
            new = proposed['services'][category][field]
            if old != new:
                changes.append({
                    'field': f'services.{category}.{field}',
                    'old': old,
                    'new': new,
                })
        for field in SERVICE_DETAIL_FIELDS[category]:
            old = original['services'][category]['details'].get(field, '')
            new = proposed['services'][category]['details'].get(field, '')
            if old != new:
                changes.append({
                    'field': f'services.{category}.details.{field}',
                    'old': old,
                    'new': new,
                })
        if category == 'health':
            old = original['services'][category]['details']['locations']
            new = proposed['services'][category]['details']['locations']
            if old != new:
                changes.append({
                    'field': 'services.health.details.locations',
                    'old': old,
                    'new': new,
                })
    return changes


class UpdateConflict(Exception):
    def __init__(self, fields):
        self.fields = fields
        super().__init__('Entity data changed after this update was submitted.')


@transaction.atomic
def approve_update_request(update_request, reviewer, note=''):
    update_request = EntityUpdateRequest.objects.select_for_update().get(pk=update_request.pk)
    if update_request.status != EntityUpdateRequest.Status.PENDING:
        return False

    entity = Entity.objects.select_for_update().get(pk=update_request.entity_id)
    if entity.is_deleted or entity.merged_into_id:
        raise UpdateConflict(['entity is no longer active'])

    original = update_request.original_data
    proposed = update_request.proposed_data
    current = snapshot_entity(entity)
    conflicts = []

    for field in ENTITY_UPDATE_FIELDS:
        old, new = original['entity'][field], proposed['entity'][field]
        if old != new and current['entity'][field] not in (old, new):
            conflicts.append(field)

    for category, _ in ServiceCategory.choices:
        for field in SERVICE_UPDATE_FIELDS:
            old = original['services'][category][field]
            new = proposed['services'][category][field]
            now = current['services'][category][field]
            if old != new and now not in (old, new):
                conflicts.append(f'services.{category}.{field}')
        for field in SERVICE_DETAIL_FIELDS[category]:
            old = original['services'][category]['details'].get(field, '')
            new = proposed['services'][category]['details'].get(field, '')
            now = current['services'][category]['details'].get(field, '')
            if old != new and now not in (old, new):
                conflicts.append(f'services.{category}.details.{field}')
        if category == 'health':
            old = original['services'][category]['details']['locations']
            new = proposed['services'][category]['details']['locations']
            now = current['services'][category]['details']['locations']
            if old != new and now not in (old, new):
                conflicts.append('services.health.details.locations')

    if conflicts:
        raise UpdateConflict(conflicts)

    changes = []
    for field in ENTITY_UPDATE_FIELDS:
        old, new = original['entity'][field], proposed['entity'][field]
        now = current['entity'][field]
        if old != new and now != new:
            setattr(entity, field, new)
            changes.append({'field': field, 'old': now, 'new': new})

    if any(change['field'] == 'name' for change in changes):
        entity.normalized_name = normalize_name(entity.name)
    if changes:
        entity.save()

    for category, _ in ServiceCategory.choices:
        field_changes = []
        detail_changes = []
        for field in SERVICE_UPDATE_FIELDS:
            old = original['services'][category][field]
            new = proposed['services'][category][field]
            now = current['services'][category][field]
            if old != new and now != new:
                field_changes.append({'field': field, 'old': now, 'new': new})

        details = dict(current['services'][category]['details'])
        for field in SERVICE_DETAIL_FIELDS[category]:
            old = original['services'][category]['details'].get(field, '')
            new = proposed['services'][category]['details'].get(field, '')
            now = current['services'][category]['details'].get(field, '')
            if old != new and now != new:
                detail_changes.append({'field': field, 'old': now, 'new': new})
                if new in ('', None):
                    details.pop(field, None)
                else:
                    details[field] = new

        if category == 'health':
            old = original['services'][category]['details']['locations']
            new = proposed['services'][category]['details']['locations']
            now = current['services'][category]['details']['locations']
            if old != new and now != new:
                detail_changes.append({'field': 'locations', 'old': now, 'new': new})
                details['locations'] = [
                    location
                    for location in new
                    if any(value not in ('', None) for value in location.values())
                ]

        if field_changes or detail_changes:
            service, _ = Service.objects.get_or_create(entity=entity, category=category)
            for change in field_changes:
                setattr(service, change['field'], change['new'])
            if detail_changes:
                service.details = details
            service.save()
            changes.extend(
                {
                    'field': f'services.{category}.{change["field"]}',
                    'old': change['old'],
                    'new': change['new'],
                }
                for change in field_changes
            )
            changes.extend(
                {
                    'field': f'services.{category}.details.{change["field"]}',
                    'old': change['old'],
                    'new': change['new'],
                }
                for change in detail_changes
            )

    update_request.status = EntityUpdateRequest.Status.APPROVED
    update_request.reviewed_by = reviewer
    update_request.reviewed_at = timezone.now()
    update_request.review_note = note
    update_request.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'review_note'])

    if changes:
        EntityEvent.objects.create(
            entity=entity,
            action=EntityEvent.Action.UPDATED,
            source=EntityEvent.Source.PUBLIC,
            user=reviewer,
            update_request=update_request,
            changes=changes,
            note=note,
        )
    return True
