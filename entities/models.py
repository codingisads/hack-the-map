from django.conf import settings
from django.db import models
from django.utils import timezone


class ServiceCategory(models.TextChoices):
    SLEEP = 'sleep', 'Dormir'
    REST = 'rest', 'Descansar'
    FOOD = 'food', 'Alimentación'
    HYGIENE = 'hygiene', 'Higiene'
    EMPLOYMENT = 'employment', 'Inserción laboral'
    STORAGE = 'storage', 'Consigna'
    ADVICE = 'advice', 'Asesoramiento'
    DRUGS = 'drugs', 'Drogodependencia'
    HEALTH = 'health', 'Salud'
    OTHER = 'other', 'Otros'


class Access(models.TextChoices):
    UNKNOWN = '', 'Sin respuesta'
    NO = 'no', 'No'
    YES = 'yes', 'Sí'
    DIRECT = 'direct', 'Sí, de acceso directo'
    REFERRAL = 'referral', 'Sí, pero requiere derivación'


AVAILABLE_ACCESS = [Access.YES, Access.DIRECT, Access.REFERRAL]


class ImportBatch(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pendiente'
        DONE = 'done', 'Completada'
        FAILED = 'failed', 'Fallida'

    file = models.FileField(upload_to='imports/%Y/%m/')
    original_filename = models.CharField(max_length=255, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)

    rows_read = models.PositiveIntegerField(default=0)
    entities_created = models.PositiveIntegerField(default=0)
    submissions_created = models.PositiveIntegerField(default=0)
    submissions_updated = models.PositiveIntegerField(default=0)
    submissions_unchanged = models.PositiveIntegerField(default=0)
    rows_skipped = models.PositiveIntegerField(default=0)
    messages = models.JSONField(default=list, blank=True)  # warnings / errors

    class Meta:
        ordering = ['-uploaded_at']
        verbose_name = 'importación'
        verbose_name_plural = 'importaciones'

    def __str__(self):
        return f'{self.original_filename or self.file.name} ({self.uploaded_at:%Y-%m-%d %H:%M})'


class EntityQuerySet(models.QuerySet):
    def active(self):
        """Entities visible in the backoffice and the map."""
        return self.filter(is_deleted=False, merged_into__isnull=True)


class Entity(models.Model):
    class Program(models.TextChoices):
        NONE = '', 'Ninguno'
        SIS = 'sis', 'Servicio de Inserción Social (SIS)'
        SAIER = 'saier', 'Servicio de Atención a Inmigrantes, Emigrantes y Refugiados (SAIER)'
        CUESB = 'cuesb', 'Centro de Urgencias y Emergencias Sociales de Barcelona (CUESB)'

    name = models.CharField(max_length=255)
    # Lowercase, accent/punctuation-free name used to group submissions.
    normalized_name = models.CharField(max_length=255, db_index=True)
    short_name = models.CharField(max_length=255, blank=True)
    program = models.CharField(max_length=10, choices=Program.choices, blank=True)

    address = models.CharField(max_length=255, blank=True)
    how_to_get_there = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=10, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    google_maps_url = models.URLField(max_length=2000, blank=True)
    contact_person = models.CharField(max_length=255, blank=True)
    contact_email = models.CharField(max_length=255, blank=True)
    other_addresses = models.TextField(blank=True)

    # Date of the most recent submission applied to this entity.
    last_submission_at = models.DateTimeField(null=True, blank=True)

    # Logical deletion
    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    # Chosen by the team for the printed poster (not everything fits on paper).
    in_printed_guide = models.BooleanField('Sale en la guía impresa', default=False, db_index=True)

    # Manual merge of duplicates: submissions for this name go to the target.
    merged_into = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL, related_name='merged_entities'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = EntityQuerySet.as_manager()

    class Meta:
        ordering = ['name']
        indexes = [
            # Map queries filter by bounding box.
            models.Index(fields=['latitude', 'longitude'], name='entity_location_idx'),
        ]
        verbose_name = 'entidad'
        verbose_name_plural = 'entidades'

    def __str__(self):
        return self.name

    @property
    def has_location(self):
        return self.latitude is not None and self.longitude is not None

    def resolve(self):
        """Follow the merge chain to the entity that is actually in use."""
        entity, seen = self, {self.pk}
        while entity.merged_into_id and entity.merged_into_id not in seen:
            seen.add(entity.merged_into_id)
            entity = entity.merged_into
        return entity

    def soft_delete(self, user=None):
        if self.is_deleted:
            return
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=['is_deleted', 'deleted_at', 'updated_at'])
        EntityEvent.objects.create(
            entity=self, action=EntityEvent.Action.DELETED,
            source=EntityEvent.Source.MANUAL, user=user,
        )

    def restore(self, user=None):
        if not self.is_deleted:
            return
        self.is_deleted = False
        self.deleted_at = None
        self.save(update_fields=['is_deleted', 'deleted_at', 'updated_at'])
        EntityEvent.objects.create(
            entity=self, action=EntityEvent.Action.RESTORED,
            source=EntityEvent.Source.MANUAL, user=user,
        )


class Service(models.Model):
    """Current state of one service category offered by an entity."""

    entity = models.ForeignKey(Entity, on_delete=models.CASCADE, related_name='services')
    category = models.CharField(max_length=20, choices=ServiceCategory.choices)
    access = models.CharField(max_length=10, choices=Access.choices, blank=True, db_index=True)

    referral_required = models.TextField(blank=True)
    schedule = models.TextField(blank=True)
    appointment = models.TextField(blank=True)
    appointment_how = models.TextField(blank=True)
    women_service = models.TextField(blank=True)
    women_schedule = models.TextField(blank=True)
    pets = models.TextField(blank=True)
    pets_schedule = models.TextField(blank=True)
    observations = models.TextField(blank=True)
    # Category-specific answers (meals, service types, health locations...).
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['entity', 'category']
        constraints = [
            models.UniqueConstraint(fields=['entity', 'category'], name='unique_service_per_entity'),
        ]

    def __str__(self):
        return f'{self.entity} · {self.get_category_display()}'

    @property
    def is_available(self):
        return self.access in AVAILABLE_ACCESS


class Submission(models.Model):
    """One row of the Excel export: a historical snapshot of an entity."""

    submission_id = models.CharField(max_length=64, unique=True)
    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name='submissions')
    import_batch = models.ForeignKey(
        ImportBatch, null=True, blank=True, on_delete=models.SET_NULL, related_name='submissions'
    )
    submitted_at = models.DateTimeField(db_index=True)
    caller = models.CharField(max_length=255, blank=True)
    entity_name_raw = models.CharField(max_length=255)
    raw_data = models.JSONField(default=list)  # [{"col", "header", "value"}] non-empty cells
    raw_hash = models.CharField(max_length=64)
    parsed = models.JSONField(default=dict)  # normalised state (see entities.state)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-submitted_at']
        verbose_name = 'respuesta'
        verbose_name_plural = 'respuestas'

    def __str__(self):
        return f'{self.entity_name_raw} · {self.submitted_at:%Y-%m-%d}'


class EntityUpdateRequest(models.Model):
    """Publicly submitted changes awaiting an administrator's review."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pendiente'
        APPROVED = 'approved', 'Aprobada'
        REJECTED = 'rejected', 'Rechazada'

    entity = models.ForeignKey(
        Entity, on_delete=models.PROTECT, related_name='update_requests'
    )
    submitter_name = models.CharField(max_length=255)
    submitter_email = models.EmailField(blank=True)
    original_data = models.JSONField(default=dict)
    proposed_data = models.JSONField(default=dict)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    submitted_at = models.DateTimeField(auto_now_add=True, db_index=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='reviewed_entity_updates',
    )
    review_note = models.TextField(blank=True)

    class Meta:
        ordering = ['-submitted_at', '-id']
        verbose_name = 'propuesta de actualización'
        verbose_name_plural = 'propuestas de actualización'

    def __str__(self):
        return f'{self.entity} · {self.get_status_display()} · {self.submitted_at:%Y-%m-%d}'


class EntityEvent(models.Model):
    """Timeline entry: imports and manual edits on an entity."""

    class Action(models.TextChoices):
        CREATED = 'created', 'Creada'
        UPDATED = 'updated', 'Actualizada'
        HISTORICAL = 'historical', 'Respuesta histórica (no aplicada)'
        DELETED = 'deleted', 'Eliminada'
        RESTORED = 'restored', 'Restaurada'
        MERGED = 'merged', 'Fusionada'

    class Source(models.TextChoices):
        IMPORT = 'import', 'Importación de Excel'
        MANUAL = 'manual', 'Edición manual'
        PUBLIC = 'public', 'Formulario público'

    entity = models.ForeignKey(Entity, on_delete=models.CASCADE, related_name='events')
    action = models.CharField(max_length=12, choices=Action.choices)
    source = models.CharField(max_length=10, choices=Source.choices)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    submission = models.ForeignKey(
        Submission, null=True, blank=True, on_delete=models.SET_NULL, related_name='events'
    )
    update_request = models.ForeignKey(
        EntityUpdateRequest,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='events',
    )
    # [{"field": "services.food.schedule", "old": ..., "new": ...}]
    changes = models.JSONField(default=list, blank=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-occurred_at', '-id']
        verbose_name = 'evento'
        verbose_name_plural = 'eventos'

    def __str__(self):
        return f'{self.entity} · {self.get_action_display()} · {self.occurred_at:%Y-%m-%d}'
