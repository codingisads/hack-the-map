"""Column layout of the Jotform export ("Respostes Formulari").

Header names are repeated in the export (e.g. "Quin dies i horaris obriu? 8"
appears twice), so columns are mapped by position. Each position carries the
expected start of its header; ``validate_headers`` rejects a file whose layout
does not match instead of silently storing data in the wrong field.

Expected headers are compared after ``normalize_header`` (lowercase, no
accents, no punctuation).
"""
import re
import unicodedata


def normalize_header(text):
    text = unicodedata.normalize('NFKD', str(text or ''))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', ' ', text.lower()).strip()


# General fields: name -> (column index, expected header start)
GENERAL = {
    'submitted_at': (0, 'submission date'),
    'caller': (1, 'qui truca'),
    'name': (2, 'nom de l entitat'),
    'address': (3, 'carrer numero i pis'),
    'how_to_get_there': (4, 'no label'),
    'city': (5, 'ciutat'),
    'coordinates': (6, 'estat provincia'),  # holds "lat, lng"
    'postal_code': (7, 'codi postal'),
    'contact_person': (9, 'persona de contacte'),
    'contact_email': (10, 'correu electronic'),
    'other_addresses': (11, 'altres adreces'),
    'google_maps_url': (162, 'enllac al google maps'),
    'short_name': (169, 'nom de l entitat 2'),
    'submission_id': (170, 'submission id'),
}

# Common headers
_SCHEDULE = 'quin dies i horaris obriu'
_REFERRAL = 'es obligatoria la derivacio'
_APPOINTMENT = 'cal demanar cita previa'
_APPOINTMENT_HOW = 'com es demana cita previa'
_WOMEN = 'hi ha servei especific per a dones'
_WOMEN_SCHEDULE = 'en el cas que l entitat tingui'
_PETS = 'es pot accedir amb animal de companyia'
_PETS_SCHEDULE = 'quins son els horaris per accedir amb animal'
_OBSERVATIONS = 'observacions'
_SERVICE_TYPES = 'quin tipus de servei ofereixen'

# Service sections: category -> {field: (column index, expected header start)}
# Fields under "details" are category-specific and stored in Service.details.
SERVICES = {
    'sleep': {
        'access': (12, 'dormir'),
        'schedule': (13, _SCHEDULE),
        'referral_required': (14, _REFERRAL),
        'details.waiting_list': (15, 'teniu llista d espera'),
        'appointment': (16, _APPOINTMENT),
        'appointment_how': (17, _APPOINTMENT_HOW),
        'women_service': (18, _WOMEN),
        'women_schedule': (19, 'quins son els horaris del servei especific'),
        'pets': (20, _PETS),
        'observations': (21, _OBSERVATIONS),
        'pets_schedule': (101, _PETS_SCHEDULE),
    },
    'rest': {
        'access': (22, 'descansar'),
        'schedule': (23, _SCHEDULE),
        'appointment': (24, _APPOINTMENT),
        'appointment_how': (25, _APPOINTMENT_HOW),
        'women_service': (26, _WOMEN),
        'women_schedule': (27, 'quins son els horaris del servei especific'),
        'pets': (28, _PETS),
        'observations': (29, _OBSERVATIONS),
        'pets_schedule': (102, _PETS_SCHEDULE),
    },
    'food': {
        'access': (30, 'alimentacio'),
        'referral_required': (31, _REFERRAL),
        'details.meals': (32, 'quins apats oferiu'),
        'schedule': (33, 'quins dies i horaris obriu'),
        'details.food_type': (34, 'quin tipus de menjar'),
        'details.take_away': (35, 'el menjar es per emportar'),
        'appointment': (36, _APPOINTMENT),
        'appointment_how': (37, _APPOINTMENT_HOW),
        'pets': (38, _PETS),
        'observations': (39, _OBSERVATIONS),
        'pets_schedule': (103, _PETS_SCHEDULE),
    },
    'hygiene': {
        'access': (40, 'higiene'),
        'referral_required': (41, _REFERRAL),
        'details.service_types': (42, _SERVICE_TYPES),
        'schedule': (43, _SCHEDULE),
        'appointment': (44, _APPOINTMENT),
        'appointment_how': (45, _APPOINTMENT_HOW),
        'women_service': (46, _WOMEN),
        'women_schedule': (47, _WOMEN_SCHEDULE),
        'pets': (48, _PETS),
        'observations': (49, _OBSERVATIONS),
        'pets_schedule': (104, _PETS_SCHEDULE),
    },
    'employment': {
        'access': (50, 'insercio laboral'),
        'referral_required': (51, _REFERRAL),
        'details.service_types': (52, _SERVICE_TYPES),
        'details.description': (53, 'explica breument els serveis'),
        'details.requirements': (54, 'per apuntar se es necessari'),
        'schedule': (55, _SCHEDULE),
        'appointment': (56, _APPOINTMENT),
        'appointment_how': (57, _APPOINTMENT_HOW),
        'women_service': (58, _WOMEN),
        'women_schedule': (59, _WOMEN_SCHEDULE),
        'pets': (60, _PETS),
        'observations': (61, _OBSERVATIONS),
        'pets_schedule': (105, _PETS_SCHEDULE),
    },
    'storage': {
        'access': (62, 'consigna'),
        'referral_required': (63, _REFERRAL),
        'details.service_types': (64, 'aqui les persones poden deixar'),
        'schedule': (65, _SCHEDULE),
        'appointment': (66, _APPOINTMENT),
        'appointment_how': (67, _APPOINTMENT_HOW),
        'pets': (68, _PETS),
        'observations': (69, _OBSERVATIONS),
        'pets_schedule': (106, _PETS_SCHEDULE),
    },
    'advice': {
        'access': (70, 'assessorament'),
        'referral_required': (71, _REFERRAL),
        'details.service_types': (72, 'quin tipus d assessorament'),
        'schedule': (73, _SCHEDULE),
        'appointment': (74, _APPOINTMENT),
        'appointment_how': (75, _APPOINTMENT_HOW),
        'women_service': (76, _WOMEN),
        'women_schedule': (77, _WOMEN_SCHEDULE),
        'pets': (78, _PETS),
        'observations': (79, _OBSERVATIONS),
        'pets_schedule': (107, _PETS_SCHEDULE),
    },
    'drugs': {
        'access': (80, 'drogodependencia'),
        'referral_required': (81, _REFERRAL),
        'schedule': (82, _SCHEDULE),
        'appointment': (83, _APPOINTMENT),
        'appointment_how': (84, _APPOINTMENT_HOW),
        'details.consumption_room': (85, 'hi ha sala de venopuncio'),
        'women_service': (86, _WOMEN),
        'women_schedule': (87, _WOMEN_SCHEDULE),
        'pets': (88, _PETS),
        'observations': (89, _OBSERVATIONS),
        'pets_schedule': (108, _PETS_SCHEDULE),
    },
    'other': {
        # Free text instead of Sí/No: stored as description, access = yes.
        'details.description': (90, 'altres'),
        'schedule': (91, _SCHEDULE),
        'referral_required': (92, _REFERRAL),
        'appointment': (93, _APPOINTMENT),
        'appointment_how': (94, _APPOINTMENT_HOW),
        'women_service': (95, _WOMEN),
        'women_schedule': (96, _WOMEN_SCHEDULE),
        'pets': (97, _PETS),
        'observations': (98, _OBSERVATIONS),
        'pets_schedule': (117, _PETS_SCHEDULE),
    },
    'health': {
        'access': (109, 'l entitat ofereix algun servei per garantir'),
        'referral_required': (116, _REFERRAL),
        'details.health_card_required': (160, 'cal que la persona tingui targeta sanitaria'),
        'appointment': (161, _APPOINTMENT),
    },
}

# Health service locations (up to 6): field -> (column index, expected header start)
HEALTH_LOCATIONS = [
    {
        'address': (110, 'carrer i numero'),
        'how_to_get_there': (111, 'enllac a google maps'),  # mislabelled in the form
        'coordinates': (112, 'coordenades a google maps'),
        'google_maps_url': (163, 'enllac al google maps'),
        'schedule': (118, _SCHEDULE),
        'notes': (119, 'altres'),
    },
] + [
    {
        'address': (base, 'carrer i numero'),
        'how_to_get_there': (base + 1, 'com arribar'),
        'coordinates': (base + 2, 'coordenades a google maps'),
        'google_maps_url': (base + 4, 'enllac de google maps'),
        'schedule': (base + 6, _SCHEDULE),
        'notes': (base + 7, 'altres'),
    }
    for base in range(120, 160, 8)
]


def all_expected_columns():
    yield from GENERAL.values()
    for fields in SERVICES.values():
        yield from fields.values()
    for location in HEALTH_LOCATIONS:
        yield from location.values()


def validate_headers(header_row):
    """Return a list of human-readable problems (empty if the layout matches)."""
    problems = []
    for index, expected in sorted(set(all_expected_columns())):
        actual = header_row[index] if index < len(header_row) else None
        if not normalize_header(actual).startswith(expected):
            problems.append(
                f'Columna {index + 1}: se esperaba «{expected}…», pero se encontró «{actual or "(vacía)"}»'
            )
    return problems
