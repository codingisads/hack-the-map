# Hack The Map - Arrels Fundació

Mapa interactivo y backoffice de los recursos para personas sin hogar en Barcelona, hecho para la **hackathon de [Arrels Fundació](https://www.arrelsfundacio.org)** organizada por **[Capitole Consulting](https://www.capitole-consulting.com)** y **[Python Barcelona](https://pybcn.org)**.

**Demo:** [codingisads.pythonanywhere.com/map](https://codingisads.pythonanywhere.com/map/)

![Mapa de recursos de Barcelona con los filtros por servicio](docs/images/mapa.webp)

## El reto

Arrels Fundació edita la *Guia de carrer*, una guía en papel con los sitios donde una persona que vive en la calle puede dormir, comer, ducharse, guardar sus cosas o ir al médico. Para mantenerla al día, su equipo llama a cada entidad y anota las respuestas en un formulario, que acaba en un Excel.

El objetivo del proyecto es convertir ese Excel en algo vivo:

- un **backoffice** para que el equipo de Arrels mantenga los datos, con el historial de cada cambio;
- un **mapa público y accesible** para encontrar los recursos más cercanos desde el móvil;
- **PDF imprimibles** para quien no tiene móvil: una hoja personalizada de una zona y un póster con el mapa completo, al estilo de la guía en papel.

## Qué incluye

### Mapa público

- Filtros por necesidad (dormir, comer, higiene, salud...), cada una con su icono.
- Búsqueda de direcciones, lugares o entidades, y botón de **mi ubicación**.
- Elegir un punto en el mapa (arrastrable) y un **radio de búsqueda** de 250 m a 2 km: solo se muestran los recursos dentro del radio, ordenados por distancia.
- Ficha de cada recurso: dirección, cómo llegar, horarios, si hace falta derivación, servicio para mujeres, si se puede ir con perro...
- Nunca carga todas las entidades a la vez: pide solo las de la zona visible, con un máximo por petición.
- Accesible: se puede usar con teclado, los cambios se anuncian a lectores de pantalla y los colores cumplen el contraste 4,5:1.
- Privacidad: los contactos internos nunca salen en la API y la ubicación del usuario se envía redondeada (~100 m).

### PDF imprimibles

- **Hoja personalizada:** el punto y el radio elegidos (o la zona visible) con los filtros activos. Incluye un mapa numerado y, para cada recurso, solo lo imprescindible: dirección, metro, horario y avisos.
- **Póster** de 41,6 × 35,2 cm. En el anverso, el mapa de Barcelona con los recursos numerados; en el reverso, los recursos agrupados por necesidad, como la *Guia de carrer*.
- Las etiquetas del mapa se colocan solas para no taparse entre ellas.
- No caben todas las entidades en un póster, así que el equipo elige cuáles salen desde el backoffice. La página avisa si el reverso cabe en una cara.

![Hoja personalizada: recursos a menos de 1 km de un punto, con el mapa numerado](docs/images/seleccion.webp)

### Backoffice

- **Importación del Excel** del formulario: agrupa las respuestas por entidad (nombre normalizado), aplica la más reciente sin borrar los datos que ya se conocían y rechaza el fichero si cambia el formato de las columnas.
- Listado con búsqueda, orden y paginación; alta, edición y **borrado lógico** de entidades.
- **Historial** de cada entidad: importaciones, ediciones manuales y propuestas aprobadas, con el valor anterior y el nuevo.
- **Formulario público** para que las propias entidades propongan cambios, que el equipo revisa antes de aplicarlos.
- Cuentas de usuario y panel de administración de Django.

![Listado de entidades del backoffice](docs/images/backoffice.webp)

## Tecnologías

| | |
|---|---|
| Backend | Python 3.12, Django 6.1 |
| Base de datos | SQLite (PostgreSQL opcional con `DATABASE_URL`) |
| Mapa | Leaflet 1.9 y OpenStreetMap; búsqueda con Nominatim (con caché y límite de 1 petición/s) |
| Backoffice | Plantillas de Django con Bootstrap 5 |
| Excel | openpyxl |
| Despliegue | PythonAnywhere, WhiteNoise |

## Estructura

```
config/      ajustes y URLs del proyecto
entities/    modelo de datos, importación del Excel, historial y formulario público
backoffice/  gestión de entidades y revisión de propuestas
geomap/      mapa público, su API JSON y las páginas imprimibles
templates/   plantillas compartidas
static/      estilos, fuentes e imágenes compartidas
```

## Puesta en marcha

```powershell
git clone https://github.com/codingisads/hack-the-map.git
cd hack-the-map
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver
```

La base de datos no está en el repositorio: los datos son de Arrels Fundació. Para cargarlos, importa el Excel del formulario desde `/backoffice/imports/` o con:

```powershell
.\.venv\Scripts\python.exe manage.py import_excel ruta\al\export.xlsx
```

| URL | Qué es |
|---|---|
| `/map/` | Mapa público |
| `/backoffice/` | Backoffice (requiere iniciar sesión) |
| `/actualitzar/` | Formulario público para que las entidades propongan cambios |
| `/admin/` | Administración de Django |

### Tests

```powershell
.\.venv\Scripts\python.exe manage.py test
```

## API del mapa

| Endpoint | Devuelve |
|---|---|
| `GET /map/api/entities/?bbox=oeste,sur,este,norte[&services=food,sleep]` | Recursos de la zona visible (GeoJSON), con un máximo de 500 |
| `GET /map/api/entities/nearby/?lat=..&lng=..[&radius=metros]` | Recursos alrededor de un punto, ordenados por distancia |
| `GET /map/api/entities/<id>/` | Ficha pública de un recurso |
| `GET /map/api/search/?q=..` | Entidades por nombre y direcciones (Nominatim) |
| `GET /map/print/` · `GET /map/print/poster/` | Hoja personalizada y póster imprimibles |

## Despliegue

La demo está en PythonAnywhere con una base de datos que contiene **solo lo que muestra el mapa**: ni contactos, ni respuestas del Excel, ni historial, ni usuarios.

<details>
<summary>Pasos para desplegar en PythonAnywhere</summary>

1. Exporta los datos públicos desde tu base local y súbelos a tu carpeta de PythonAnywhere (pestaña *Files*):

   ```powershell
   .\.venv\Scripts\python.exe manage.py export_public_data $HOME\public_data.json
   ```

2. En una consola *Bash* de PythonAnywhere:

   ```bash
   git clone https://github.com/codingisads/hack-the-map.git && cd hack-the-map
   python3.12 -m venv ~/.venvs/hack-the-map && source ~/.venvs/hack-the-map/bin/activate
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py loaddata ~/public_data.json
   python manage.py createsuperuser
   python manage.py collectstatic --no-input
   ```

3. En la pestaña *Web*: *Add a new web app* → *Manual configuration* → Python 3.12. Configura *Source code* y *Working directory* (`/home/<usuario>/hack-the-map`), *Virtualenv* (`/home/<usuario>/.venvs/hack-the-map`), *Static files* (`/static/` → `/home/<usuario>/hack-the-map/staticfiles`) y activa *Force HTTPS*.

4. En el fichero WSGI (vive en PythonAnywhere, no en el repositorio):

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

5. Pulsa *Reload*. Para actualizar más adelante: `git pull`, `migrate`, `collectstatic` y *Reload*.

El buscador funciona en la cuenta gratuita porque `nominatim.openstreetmap.org` está en su lista de webs permitidas. Para un hosting con PostgreSQL, define `DATABASE_URL`.

</details>

## Lo que nos habría gustado implementar

- **Geolocalizar las direcciones al importar.** Ahora 33 de las 150 entidades no tienen coordenadas y no salen en el mapa.
- **Horarios estructurados** en lugar de texto libre, para poder filtrar por «abierto ahora».
- **Más idiomas** (catalán, inglés, árabe, francés...), porque muchas de las personas que usan estos recursos no hablan castellano.
- **Funcionar sin conexión** (PWA), para quien solo tiene internet a ratos.
- Un **código QR en el póster** que lleve al mapa online.
- **Generar los PDF en el servidor**, sin depender del diálogo de impresión del navegador.
- Una pantalla para **elegir las entidades del póster** viendo en directo cuánto ocupa.
- **Fusionar entidades duplicadas** desde el backoffice: el modelo ya lo permite, pero falta la interfaz.
- **Recordatorios a las entidades** para que revisen sus datos cada cierto tiempo.
