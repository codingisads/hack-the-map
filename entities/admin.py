from django.contrib import admin

from .models import Entity, EntityEvent, ImportBatch, Service, Submission


class ServiceInline(admin.TabularInline):
    model = Service
    extra = 0
    fields = ['category', 'access', 'schedule', 'pets', 'women_service']


@admin.register(Entity)
class EntityAdmin(admin.ModelAdmin):
    list_display = ['name', 'city', 'postal_code', 'has_location', 'in_printed_guide', 'last_submission_at', 'is_deleted']
    list_editable = ['in_printed_guide']  # quick marking for the printed poster
    list_filter = ['in_printed_guide', 'is_deleted', 'services__category']
    search_fields = ['name', 'normalized_name', 'address']
    readonly_fields = ['normalized_name', 'last_submission_at', 'created_at', 'updated_at']
    inlines = [ServiceInline]

    @admin.display(boolean=True, description='Ubicación')
    def has_location(self, obj):
        return obj.has_location


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ['entity_name_raw', 'entity', 'submitted_at', 'caller', 'import_batch']
    search_fields = ['entity_name_raw', 'submission_id']
    list_select_related = ['entity', 'import_batch']
    readonly_fields = [f.name for f in Submission._meta.fields] + ['parsed', 'raw_data']


@admin.register(EntityEvent)
class EntityEventAdmin(admin.ModelAdmin):
    list_display = ['entity', 'action', 'source', 'occurred_at', 'user']
    list_filter = ['action', 'source']
    list_select_related = ['entity', 'user']


@admin.register(ImportBatch)
class ImportBatchAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'status', 'uploaded_by', 'rows_read', 'entities_created',
                    'submissions_created', 'submissions_updated', 'rows_skipped']
    readonly_fields = [f.name for f in ImportBatch._meta.fields]
