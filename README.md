# hack-the-map

Django project with a backoffice to manage entities (imported from an Excel export) and an interactive map fed by them.

## Structure

```
config/     project settings and root URLs
entities/   entity data model, Excel import, backoffice (list, detail, history)
geomap/     interactive map (pending)
templates/  shared templates
static/     shared static files
```

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```
