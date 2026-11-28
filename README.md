# hack-the-map

Django project with a backoffice to manage entities (imported from an Excel export) and an interactive map fed by them.

## Structure

```
config/     project settings and root URLs
backoffice/ Django app scaffold for backoffice-specific features
entities/   entity data model, Excel import, and current backoffice views
geomap/     public interactive map and its JSON API
templates/  shared templates
static/     shared static files
```

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver
```

## Importing the Excel export

Open the entity list at `/backoffice/`. Select an entity to edit its name, address, and service schedules. Upload the form export (.xlsx) at `/backoffice/imports/`; view import history at `/backoffice/imports/history/`. You can also import from the command line:

```powershell
.\.venv\Scripts\python.exe manage.py import_excel path\to\export.xlsx
```

- Each row is stored as a submission, identified by its `Submission ID`; re-importing the same file adds nothing.
- Rows are grouped into entities by normalised name (case, accents and punctuation ignored).
- The newest submission becomes the entity's current state. Empty fields keep the previous value; older submissions are kept as history.
- Every change is logged in the entity's timeline (`EntityEvent`).
- Columns are mapped by position (`entities/excel/columns.py`). If the form layout changes, the import is rejected with the list of mismatching columns.

## Map

Public map at `/map/` (Leaflet + OpenStreetMap tiles). It never loads every entity at once:

- `GET /map/api/entities/?bbox=west,south,east,north[&services=food,sleep][&limit=300]` returns only the active, located entities inside the visible area, as GeoJSON points (id, name, available services). `bbox` is required; responses are capped at 500 and flagged `truncated` when cut.
- `GET /map/api/entities/<id>/` returns one entity's public card. It is fetched only when a marker is clicked.
- Contact person and e-mail are never exposed by the map API.

## Tests

```powershell
.\.venv\Scripts\python.exe manage.py test
```

## Before pushing changes

Pull the latest changes before pushing your work:

```powershell
git pull
git push
```
