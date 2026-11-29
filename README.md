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

## Despliegue en PythonAnywhere

La base de datos no está en el repositorio. En producción la app usa un SQLite en el disco de PythonAnywhere con **solo los datos públicos del mapa** (entidades con ubicación, sus campos públicos y sus servicios): ni contactos, ni respuestas del Excel, ni historial, ni usuarios.

**1. Exporta los datos públicos** desde tu base local (fuera del repositorio) y súbelos a tu carpeta personal de PythonAnywhere desde la pestaña *Files*:

```powershell
.\.venv\Scripts\python.exe manage.py export_public_data $HOME\public_data.json
```

**2. En una consola *Bash* de PythonAnywhere** (Django 6.1 necesita Python 3.12 o superior):

```bash
git clone https://github.com/codingisads/hack-the-map.git
cd hack-the-map
python3.12 -m venv ~/.venvs/hack-the-map
source ~/.venvs/hack-the-map/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py loaddata ~/public_data.json
python manage.py createsuperuser
python manage.py collectstatic --no-input
```

**3. En la pestaña *Web***: *Add a new web app* → *Manual configuration* → la misma versión de Python. Después:

- *Source code*: `/home/<usuario>/hack-the-map`
- *Virtualenv*: `/home/<usuario>/.venvs/hack-the-map`
- *Static files*: URL `/static/` → directorio `/home/<usuario>/hack-the-map/staticfiles`
- *Force HTTPS*: activado

**4. Edita el fichero WSGI** (enlace en la misma pestaña) y deja solo esto. Este fichero vive en PythonAnywhere, no en el repositorio, así que la clave no se publica:

```python
import os
import sys

path = '/home/<usuario>/hack-the-map'
if path not in sys.path:
    sys.path.insert(0, path)

os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
os.environ['DJANGO_SECRET_KEY'] = '<clave aleatoria larga>'
os.environ['DJANGO_DEBUG'] = '0'
os.environ['DJANGO_ALLOWED_HOSTS'] = '<usuario>.pythonanywhere.com'

from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
```

Para generar la clave: `python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"`.

**5. Pulsa *Reload*** y abre `https://<usuario>.pythonanywhere.com/map/`.

**Actualizar después de un cambio** (en la consola Bash, con el virtualenv activado):

```bash
cd ~/hack-the-map && git pull && python manage.py migrate && python manage.py collectstatic --no-input
```

y *Reload* en la pestaña *Web*.

Notas:

- Las cuentas gratuitas solo pueden conectarse a webs de una lista permitida; el buscador usa `nominatim.openstreetmap.org`, que está en ella.
- La web gratuita se desactiva si no se pulsa *Run until 3 months from today* en la pestaña *Web* de vez en cuando.
- Para un hosting con PostgreSQL (Render, por ejemplo), define `DATABASE_URL`; sin ella la app usa SQLite.

## User accounts

Users can create a regular account from the sign-in page at `/accounts/register/`. New accounts can access the backoffice but do not have Django admin privileges. Use `createsuperuser` above for administrative access.

## Importing the Excel export

Open the entity list at `/backoffice/`. Select an entity to edit its name, address, and service schedules. Upload the form export (.xlsx) at `/backoffice/imports/`; view import history at `/backoffice/imports/history/`. You can also import from the command line:

```powershell
.\.venv\Scripts\python.exe manage.py import_excel path\to\export.xlsx
```

- Each row is stored as a submission, identified by its `Submission ID`; re-importing the same file adds nothing.
- Rows are grouped into entities by normalised name (case, accents and punctuation ignored).
- The newest submission becomes the entity's current state. Empty fields keep the previous value; older submissions are kept as history.
- Every change is logged in the entity's timeline (`EntityEvent`).
- Deleting an entity from the editor is logical: it is hidden from active views but its data and history remain stored.
- Columns are mapped by position (`entities/excel/columns.py`). If the form layout changes, the import is rejected with the list of mismatching columns.

## Public entity updates

Entities can propose updates at `/actualitzar/`. The public form is prefilled after an entity is selected and includes its location and service data. Existing contact details are not shown; they can be changed only after the submitter explicitly enables that section. Submissions are stored as pending proposals and do not modify the published entity.

Staff users review proposals at `/backoffice/actualizaciones/` and can approve or reject them. Approval applies the proposed changes, records an `EntityEvent` linked to the request, and keeps accepted and rejected proposals in the history at `/backoffice/actualizaciones/historial/`. Approval is blocked if a proposed field changed after submission, preventing newer data from being silently overwritten.

## Map

Public map at `/map/` (Leaflet + OpenStreetMap tiles). It never loads every entity at once:

- `GET /map/api/entities/?bbox=west,south,east,north[&services=food,sleep][&limit=300]` returns only the active, located entities inside the visible area, as GeoJSON points (id, name, available services). `bbox` is required; responses are capped at 500 and flagged `truncated` when cut.
- `GET /map/api/entities/<id>/` returns one entity's public card. It is fetched only when a marker is clicked.
- `GET /map/api/entities/nearby/?lat=..&lng=..[&radius=metres][&services=..]` returns the entities around a point, sorted by distance: every one inside `radius` (100–10000 m), or the closest ones when no radius is given.
- A location can be chosen by searching, with the "my location" button, or with "Elige un punto en el mapa" (click on the map; the point can then be dragged). While a location is chosen the map only shows the resources inside the radius (slider with anchors: 250 m, 500 m, 1 km, 1.5 km, 2 km), and the location button turns red to clear it.
- `GET /map/api/search/?q=..` matches entity names and geocodes the text as an address with [Nominatim](https://nominatim.org/) (cached, max 1 request/second). Optional env vars: `GEOCODER_USER_AGENT`, `GEOCODER_VIEWBOX`.
- The "my location" button uses the browser's geolocation; the position is sent to the server rounded to ~100 m and exact distances are computed in the browser.
- Contact person and e-mail are never exposed by the map API.
- Accessibility: every marker is also listed in the sidebar, markers are keyboard-focusable, status changes are announced (`aria-live`), and colours keep a 4.5:1 contrast.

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
