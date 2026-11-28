/* Interactive map of entities.
 *
 * Data loading (never "load everything"):
 * - Markers: only entities inside the visible area (+ margin), requested after
 *   the map stops moving, cancelling in-flight requests. If the loaded area
 *   already covers the view, nothing is requested. The server caps responses.
 * - Details: fetched only when an entity is opened, then cached.
 * - Nearby: closest entities to a searched place or to the user's location.
 *
 * Privacy: the user's position is sent to our server rounded to ~100 m;
 * exact distances are computed here in the browser.
 *
 * Accessibility: everything on the map is also reachable from the result
 * list (keyboard, screen readers); markers are focusable buttons; status
 * changes are announced through an aria-live region.
 */
(function () {
  'use strict';

  const DEBOUNCE_MS = 250;
  const PADDING = 0.25;           // extra area loaded around the view
  const VISIBLE_LIST_MAX = 50;    // items listed for the visible area
  const NEARBY_MAX = 50;          // max items listed around a point
  const RADIUS_MARGIN_M = 150;    // covers the ~100 m rounding of the point sent to the server
  const REDUCED_MOTION = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const LABELS = {
    referral_required: 'Derivación obligatoria',
    schedule: 'Horario',
    appointment: 'Cita previa',
    appointment_how: 'Cómo pedir cita',
    women_service: 'Servicio para mujeres',
    women_schedule: 'Horario para mujeres',
    pets: 'Animales de compañía',
    pets_schedule: 'Horario de acceso con animales',
    observations: 'Observaciones',
    waiting_list: 'Lista de espera',
    meals: 'Comidas',
    food_type: 'Tipo de comida',
    take_away: 'Para llevar',
    service_types: 'Tipos de servicio',
    description: 'Descripción',
    requirements: 'Requisitos',
    consumption_room: 'Sala de consumo',
    health_card_required: 'Tarjeta sanitaria necesaria',
    address: 'Dirección',
    how_to_get_there: 'Cómo llegar',
    notes: 'Otras observaciones',
  };

  // ------------------------------------------------------------ elements
  const $ = (id) => document.getElementById(id);
  const mapEl = $('map');
  const sidebarEl = document.querySelector('.sidebar');
  const statusEl = $('status');
  const resultsEl = $('results');
  const resultsTitleEl = $('results-title');
  const resultsListEl = $('results-list');
  const resultsMoreEl = $('results-more');
  const searchForm = $('search-form');
  const searchInput = $('search-input');
  const searchResultsEl = $('search-results');
  const searchResultsBody = $('search-results-body');
  const locateBtn = $('locate-btn');
  const radiusInput = $('radius-range');
  const radiusTicks = Array.from(document.querySelectorAll('.radius__ticks span'));
  const radiusBox = $('radius');
  const radiusHint = $('radius-hint');
  const RADIUS_STOPS = JSON.parse($('radius-stops-data').textContent);  // metres per anchor
  const resultsDetails = $('results-details');
  const clearFiltersBtn = $('clear-filters');
  const detailEl = $('detail');
  const filterInputs = Array.from(document.querySelectorAll('input[name="service"]'));

  const config = JSON.parse($('map-config').textContent);
  const urls = {
    entities: mapEl.dataset.entitiesUrl,
    nearby: mapEl.dataset.nearbyUrl,
    search: mapEl.dataset.searchUrl,
    detail: (id) => mapEl.dataset.detailUrl.replace(/0\/$/, `${id}/`),
  };
  const CATEGORY_LABELS = Object.fromEntries(
    filterInputs.map((input) => [input.value, input.closest('label').textContent.trim()]),
  );

  // ------------------------------------------------------------ map
  const map = L.map(mapEl, { zoomControl: false }).setView(config.center, config.zoom);
  L.control.zoom({ position: 'topright', zoomInTitle: 'Acercar', zoomOutTitle: 'Alejar' }).addTo(map);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    // OSM blocks browser tile requests without a Referer, and Django sends
    // "Referrer-Policy: same-origin" for the whole site. Send only our origin.
    referrerPolicy: 'strict-origin-when-cross-origin',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);

  // "Choose a point" button, on the map (bottom-left corner).
  const PickControl = L.Control.extend({
    options: { position: 'bottomleft' },
    onAdd() {
      const container = L.DomUtil.create('div', 'pick-control');
      container.innerHTML = '<button type="button" id="pick-btn" class="tool-btn" aria-pressed="false">'
        + '<svg class="icon" aria-hidden="true"><use href="#icon-pin"></use></svg>'
        + '<span>Seleccionar un punto del mapa</span></button>';
      // Clicking the button must not count as a click on the map.
      L.DomEvent.disableClickPropagation(container);
      L.DomEvent.disableScrollPropagation(container);
      return container;
    },
  });
  new PickControl().addTo(map);
  const pickBtn = $('pick-btn');

  // ------------------------------------------------------------ state
  const markers = new Map();      // id -> L.marker
  const features = new Map();     // id -> {id, name, latitude, longitude, services}
  const detailCache = new Map();  // id -> detail JSON
  let loaded = null;              // { bounds, services, truncated }
  let viewController = null;
  let nearbyController = null;
  let timer = null;
  let selectedId = null;
  let point = null;               // { lat, lng, label, kind: 'search' | 'geo' | 'pick' }
  let pointLayer = null;
  let radiusCircle = null;
  let picking = false;
  let nearby = [];                // results around `point`

  // ------------------------------------------------------------ helpers
  function el(tag, { text, className, attrs } = {}, children = []) {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = text;
    if (className) node.className = className;
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    node.append(...children);
    return node;
  }

  function icon(name, className = 'icon') {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', className);
    svg.setAttribute('aria-hidden', 'true');
    const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    use.setAttribute('href', `#icon-${name}`);
    svg.append(use);
    return svg;
  }

  const CATEGORY_ORDER = filterInputs.map((input) => input.value);
  function sortServices(services) {
    return [...services].sort((a, b) => CATEGORY_ORDER.indexOf(a) - CATEGORY_ORDER.indexOf(b));
  }

  function serviceIcons(unsorted) {
    const services = sortServices(unsorted);
    const wrapper = el('span', { className: 'service-icons' });
    for (const category of services) {
      // Decorative for screen readers (the hidden text below names them); title for mouse users.
      wrapper.append(el('span', {
        className: `service-icon cat-${category}`,
        attrs: { title: CATEGORY_LABELS[category], 'aria-hidden': 'true' },
      }, [icon(category)]));
    }
    if (services.length) {
      wrapper.append(el('span', {
        className: 'visually-hidden',
        text: `Servicios: ${services.map((s) => CATEGORY_LABELS[s]).join(', ')}`,
      }));
    }
    return wrapper;
  }

  function selectedServices() {
    return filterInputs.filter((input) => input.checked).map((input) => input.value);
  }

  function setStatus(text, warning = false) {
    statusEl.textContent = text;
    statusEl.classList.toggle('warning', warning);
  }

  function moveTo(latlng, zoom) {
    if (REDUCED_MOTION) map.setView(latlng, zoom);
    else map.flyTo(latlng, zoom, { duration: 0.8 });
  }

  function distanceM(lat1, lng1, lat2, lng2) {
    const rad = Math.PI / 180;
    const dp = (lat2 - lat1) * rad;
    const dl = (lng2 - lng1) * rad;
    const a = Math.sin(dp / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dl / 2) ** 2;
    return 2 * 6371000 * Math.asin(Math.sqrt(a));
  }

  const resources = (n) => `${n} ${n === 1 ? 'recurso' : 'recursos'}`;

  const kmFormat = new Intl.NumberFormat('es', { maximumFractionDigits: 1 });
  function formatDistance(meters) {
    if (meters < 1000) return `${Math.max(10, Math.round(meters / 10) * 10)} m`;
    return `${kmFormat.format(meters / 1000)} km`;
  }

  async function getJSON(url, signal) {
    const response = await fetch(url, { signal, headers: { Accept: 'application/json' } });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  // ------------------------------------------------------------ markers
  function markerIcon(feature) {
    const active = selectedServices();
    // Icon of the filtered service; with a single service, that service's icon;
    // otherwise a generic pin with the number of services.
    const category = active.find((s) => feature.services.includes(s))
      || (feature.services.length === 1 ? feature.services[0] : undefined);
    const content = category
      ? `<svg class="icon" aria-hidden="true"><use href="#icon-${category}"></use></svg>`
      : `<span aria-hidden="true">${feature.services.length || ''}</span>`;
    return L.divIcon({
      className: 'map-pin',
      html: `<span class="map-pin__body ${category ? `cat-${category}` : ''}"><span class="map-pin__content">${content}</span></span>`,
      iconSize: [34, 34],
      // The rotated square's tip sits half a diagonal (24px) below its centre.
      iconAnchor: [17, 41],
      tooltipAnchor: [0, -26],
    });
  }

  function markerLabel(feature) {
    const services = sortServices(feature.services).map((s) => CATEGORY_LABELS[s]).join(', ');
    return services ? `${feature.name}. Servicios: ${services}` : feature.name;
  }

  function syncMarkers(list) {
    const keep = new Set();
    for (const feature of list) {
      keep.add(feature.id);
      features.set(feature.id, feature);
      if (markers.has(feature.id)) continue;
      const marker = L.marker([feature.latitude, feature.longitude], {
        icon: markerIcon(feature),
        keyboard: true,
        title: markerLabel(feature),
        alt: feature.name,
        riseOnHover: true,
      })
        .bindTooltip(feature.name, { direction: 'top' })
        .on('click', (event) => {
          // While choosing a point, a click on a marker also places the point.
          if (picking) setPoint(event.latlng.lat, event.latlng.lng, 'el punto seleccionado', 'pick');
          else openEntity(feature.id);
        })
        .addTo(map);
      markers.set(feature.id, marker);
      if (feature.id === selectedId) marker.getElement()?.classList.add('is-selected');
    }
    for (const [id, marker] of markers) {
      if (!keep.has(id)) {
        marker.remove();
        markers.delete(id);
      }
    }
  }

  function clearMarkers() {
    for (const marker of markers.values()) marker.remove();
    markers.clear();
    loaded = null;
  }

  function highlight(id) {
    if (selectedId !== null) markers.get(selectedId)?.getElement()?.classList.remove('is-selected');
    selectedId = id;
    if (id !== null) markers.get(id)?.getElement()?.classList.add('is-selected');
    resultsListEl.querySelectorAll('.result').forEach((button) => {
      button.classList.toggle('is-selected', Number(button.dataset.id) === id);
    });
  }

  // ------------------------------------------------------------ visible area
  function scheduleLoad() {
    clearTimeout(timer);
    timer = setTimeout(loadVisible, DEBOUNCE_MS);
  }

  async function loadVisible() {
    // With a chosen point, the map shows only what is inside the radius
    // (see loadNearby), so panning doesn't bring the other markers back.
    if (point) return;
    const view = map.getBounds();
    const services = selectedServices().sort().join(',');
    if (loaded && !loaded.truncated && loaded.services === services && loaded.bounds.contains(view)) {
      renderList();
      return;
    }

    const area = view.pad(PADDING);
    const params = new URLSearchParams({
      bbox: [area.getWest(), area.getSouth(), area.getEast(), area.getNorth()].map((n) => n.toFixed(5)).join(','),
    });
    if (services) params.set('services', services);

    viewController?.abort();
    viewController = new AbortController();
    try {
      const data = await getJSON(`${urls.entities}?${params}`, viewController.signal);
      syncMarkers(data.features.map((f) => ({
        id: f.properties.id,
        name: f.properties.name,
        services: f.properties.services,
        latitude: f.geometry.coordinates[1],
        longitude: f.geometry.coordinates[0],
      })));
      loaded = { bounds: area, services, truncated: data.truncated };
      if (data.truncated) {
        setStatus(`Se muestran los primeros ${data.limit} recursos. Acerca el mapa para verlos todos.`, true);
      } else if (!point) {
        setStatus('');
      }
      renderList();
    } catch (error) {
      if (error.name === 'AbortError') return;
      setStatus('No se han podido cargar los recursos. Inténtalo de nuevo.', true);
      console.error(error);
    }
  }

  // ------------------------------------------------------------ result list
  function resultItem(item) {
    const meta = [];
    if (item.distance_m !== undefined) meta.push(el('span', { className: 'result__distance', text: formatDistance(item.distance_m) }));
    if (item.address) meta.push(document.createTextNode(`${meta.length ? ' · ' : ''}${item.address}`));

    const button = el('button', {
      className: `result${item.id === selectedId ? ' is-selected' : ''}`,
      attrs: { type: 'button', 'data-id': item.id },
    }, [
      el('span', { className: 'result__pin' }, [icon('pin')]),
      el('span', { className: 'result__body' }, [
        el('span', { className: 'result__name', text: item.name }),
        meta.length ? el('span', { className: 'result__meta' }, meta) : '',
        serviceIcons(item.services || []),
      ]),
    ]);
    button.addEventListener('click', () => openEntity(item.id, { fly: true, data: item }));
    return el('li', {}, [button]);
  }

  function renderList() {
    let items;
    if (point) {
      items = nearby;
      resultsTitleEl.textContent = `A menos de ${radiusLabel()} ${pointPhrase()}`;
      resultsMoreEl.hidden = true;
    } else {
      const view = map.getBounds();
      const visible = Array.from(features.values())
        .filter((f) => markers.has(f.id) && view.contains([f.latitude, f.longitude]))
        .sort((a, b) => a.name.localeCompare(b.name, 'es'));
      items = visible.slice(0, VISIBLE_LIST_MAX);
      resultsTitleEl.textContent = `${resources(visible.length)} en la zona visible`;
      resultsMoreEl.hidden = visible.length <= VISIBLE_LIST_MAX;
      resultsMoreEl.textContent = `Se muestran los ${VISIBLE_LIST_MAX} primeros. Acerca el mapa o busca una dirección.`;
    }
    resultsListEl.replaceChildren(...items.map(resultItem));
    if (!items.length) {
      resultsListEl.append(el('li', { className: 'hint', text: point
        ? `No hay recursos a menos de ${radiusLabel()}. Prueba con un radio mayor o cambia los filtros.`
        : 'No hay recursos en esta zona. Aleja el mapa o cambia los filtros.' }));
    }
  }

  // ------------------------------------------------------------ point + radius
  function currentRadius() { return RADIUS_STOPS[Number(radiusInput.value)]; }

  // The radius only makes sense around a chosen location.
  function setRadiusEnabled(enabled) {
    radiusInput.disabled = !enabled;
    radiusBox.classList.toggle('is-disabled', !enabled);
    radiusHint.hidden = enabled;
    updateLocateButton(enabled);
  }

  // One button: "use my location" or, once a location is chosen, "clear it".
  function updateLocateButton(hasPoint) {
    const label = hasPoint ? 'Quitar ubicación y mostrar todos los recursos' : 'Mostrar recursos cerca de mi ubicación';
    locateBtn.classList.toggle('is-active', hasPoint);
    locateBtn.setAttribute('aria-label', label);
    locateBtn.title = hasPoint ? 'Quitar ubicación' : 'Mi ubicación';
    locateBtn.querySelector('use').setAttribute('href', hasPoint ? '#icon-locate-off' : '#icon-locate');
  }
  function radiusLabel() { return formatRadius(currentRadius()); }
  function formatRadius(meters) {
    return meters < 1000 ? `${meters} m` : `${kmFormat.format(meters / 1000)} km`;
  }

  // No separate value label: the active anchor is highlighted under the slider,
  // and screen readers get the value through aria-valuetext.
  function showRadius() {
    radiusInput.setAttribute('aria-valuetext', radiusLabel());
    radiusTicks.forEach((tick, index) => tick.classList.toggle('is-active', index === Number(radiusInput.value)));
  }

  function pointTitle() {
    if (point.kind === 'geo') return 'Tu ubicación';
    if (point.kind === 'pick') return 'Punto seleccionado';
    return point.label;
  }

  function pointPhrase() {
    if (point.kind === 'geo') return 'de tu';
    if (point.kind === 'pick') return 'del punto seleccionado';
    return `de «${point.label}»`;
  }

  function setPoint(lat, lng, label, kind) {
    point = { lat, lng, label, kind };
    cancelPick();
    setRadiusEnabled(true);
    resultsDetails.open = true;  // the user asked for what is around this point
    drawPoint();
    fitToRadius();
    loadNearby();
  }

  function drawPoint() {
    pointLayer?.remove();
    const title = pointTitle();
    const marker = L.marker([point.lat, point.lng], {
      icon: L.divIcon({
        className: 'point-handle',
        html: `<span class="point-marker point-marker--${point.kind}"></span>`,
        iconSize: [18, 18],
        iconAnchor: [9, 9],
      }),
      draggable: true,
      keyboard: false,
      title: `${title}. Arrástralo para ajustar la ubicación.`,
      zIndexOffset: 900,
    }).bindTooltip(title);
    marker.on('dragend', () => {
      const { lat, lng } = marker.getLatLng();
      point = { lat, lng, label: 'el punto seleccionado', kind: 'pick' };
      drawPoint();
      loadNearby();
    });
    radiusCircle = L.circle([point.lat, point.lng], {
      radius: currentRadius(), color: '#0b5cad', weight: 2, dashArray: '6 6', fillOpacity: 0.06, interactive: false,
    });
    pointLayer = L.layerGroup([radiusCircle, marker]).addTo(map);
  }

  function fitToRadius() {
    const bounds = radiusCircle.getBounds();
    // Vector shapes projected in the middle of a zoom animation can end up
    // shifted; once the map settles, put the circle and the point back on
    // the chosen location.
    map.once('moveend', () => {
      if (!point || !pointLayer) return;
      pointLayer.eachLayer((layer) => layer.setLatLng([point.lat, point.lng]));
    });
    if (REDUCED_MOTION) map.fitBounds(bounds, { padding: [24, 24] });
    else map.flyToBounds(bounds, { padding: [24, 24], duration: 0.8 });
  }

  function clearPoint() {
    point = null;
    nearby = [];
    nearbyController?.abort();
    cancelPick();
    setRadiusEnabled(false);
    pointLayer?.remove();
    pointLayer = null;
    radiusCircle = null;
    setStatus('');
    // Back to showing every resource in the visible area.
    clearMarkers();
    loadVisible();
    searchInput.focus();
  }

  async function loadNearby() {
    if (!point) return;
    const radius = currentRadius();
    const params = new URLSearchParams({
      // ~100 m precision is enough to pick candidates (hence the margin);
      // the exact distance and the radius cut are applied below.
      lat: point.lat.toFixed(3),
      lng: point.lng.toFixed(3),
      radius: String(Math.min(radius + RADIUS_MARGIN_M, 10000)),
      limit: String(NEARBY_MAX),
    });
    const services = selectedServices();
    if (services.length) params.set('services', services.join(','));

    nearbyController?.abort();
    nearbyController = new AbortController();
    setStatus('Buscando recursos cercanos…');
    try {
      const data = await getJSON(`${urls.nearby}?${params}`, nearbyController.signal);
      nearby = data.results
        .map((item) => ({ ...item, distance_m: distanceM(point.lat, point.lng, item.latitude, item.longitude) }))
        .filter((item) => item.distance_m <= radius)
        .sort((a, b) => a.distance_m - b.distance_m);
      syncMarkers(nearby);  // hide everything outside the radius
      loaded = null;        // the visible-area cache no longer matches the markers
      const filters = services.length ? ' con los filtros seleccionados' : '';
      if (!nearby.length) {
        setStatus(`No hay recursos a menos de ${radiusLabel()}${filters}. Prueba con un radio mayor.`, true);
      } else {
        const count = data.truncated
          ? `Más de ${NEARBY_MAX} recursos a menos de ${radiusLabel()}${filters}; se muestran los ${NEARBY_MAX} más cercanos`
          : `${resources(nearby.length)} a menos de ${radiusLabel()}${filters}`;
        setStatus(`${count}. El más cercano está a ${formatDistance(nearby[0].distance_m)}.`);
      }
      renderList();
      showDetail(false);
    } catch (error) {
      if (error.name === 'AbortError') return;
      setStatus('No se han podido cargar los recursos cercanos.', true);
    }
  }

  // ------------------------------------------------------------ pick a point
  function startPick() {
    picking = true;
    pickBtn.setAttribute('aria-pressed', 'true');
    mapEl.classList.add('is-picking');
    setStatus('Haz clic en el mapa para seleccionar un punto o pulsa Intro con el mapa seleccionado para elegir el centro. Pulsa Esc para cancelar.');
    mapEl.focus({ preventScroll: true });
  }

  function cancelPick() {
    picking = false;
    pickBtn.setAttribute('aria-pressed', 'false');
    mapEl.classList.remove('is-picking');
  }

  pickBtn.addEventListener('click', () => {
    if (picking) {
      cancelPick();
      setStatus('');
    } else {
      startPick();
    }
  });
  map.on('click', (event) => {
    if (picking) setPoint(event.latlng.lat, event.latlng.lng, 'el punto seleccionado', 'pick');
  });
  mapEl.addEventListener('keydown', (event) => {
    if (picking && event.key === 'Enter') {
      event.preventDefault();
      const center = map.getCenter();
      setPoint(center.lat, center.lng, 'el punto seleccionado', 'pick');
    }
  });
  // Radius slider: the circle follows the thumb live; results reload when it
  // stops moving (debounced, so dragging or holding an arrow key is cheap).
  let radiusTimer = null;
  radiusInput.addEventListener('input', () => {
    showRadius();
    if (!point) return;
    radiusCircle.setRadius(currentRadius());
    clearTimeout(radiusTimer);
    radiusTimer = setTimeout(loadNearby, 400);
  });
  radiusInput.addEventListener('change', () => {
    if (!point) return;
    clearTimeout(radiusTimer);
    fitToRadius();
    loadNearby();
  });
  showRadius();
  setRadiusEnabled(false);

  // ------------------------------------------------------------ geolocation
  locateBtn.addEventListener('click', () => {
    if (point) {
      clearPoint();
      locateBtn.focus();
      return;
    }
    if (!('geolocation' in navigator)) {
      setStatus('Tu navegador no permite obtener la ubicación.', true);
      return;
    }
    locateBtn.setAttribute('aria-busy', 'true');
    setStatus('Obteniendo tu ubicación…');
    navigator.geolocation.getCurrentPosition(
      (position) => {
        locateBtn.removeAttribute('aria-busy');
        const { latitude, longitude } = position.coords;
        searchResultsEl.hidden = true;
        setPoint(latitude, longitude, 'tu ubicación', 'geo');
      },
      (error) => {
        locateBtn.removeAttribute('aria-busy');
        const messages = {
          1: 'No has dado permiso para acceder a tu ubicación. Puedes activarlo en la configuración del navegador o buscar una dirección.',
          2: 'No se ha podido determinar tu ubicación. Intenta buscar una dirección.',
          3: 'Se ha agotado el tiempo para obtener tu ubicación. Inténtalo de nuevo.',
        };
        setStatus(messages[error.code] || 'No se ha podido obtener tu ubicación.', true);
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 },
    );
  });

  // ------------------------------------------------------------ search
  searchForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const query = searchInput.value.trim();
    if (query.length < 2) {
      setStatus('Escribe al menos 2 caracteres para buscar.', true);
      searchInput.focus();
      return;
    }
    setStatus('Buscando…');
    try {
      const data = await getJSON(`${urls.search}?${new URLSearchParams({ q: query })}`);
      renderSearchResults(query, data);
    } catch (error) {
      setStatus('No se ha podido realizar la búsqueda. Inténtalo de nuevo.', true);
    }
  });

  function renderSearchResults(query, data) {
    const nodes = [];
    if (data.entities.length) {
      nodes.push(el('h3', { className: 'group-title', text: 'Entidades' }));
      nodes.push(el('ol', { className: 'result-list' }, data.entities.map(resultItem)));
    }
    if (data.places.length) {
      nodes.push(el('h3', { className: 'group-title', text: 'Direcciones y lugares' }));
      nodes.push(el('ol', { className: 'result-list' }, data.places.map((place) => {
        const button = el('button', { className: 'result', attrs: { type: 'button' } }, [
          el('span', { className: 'result__pin' }, [icon('locate')]),
          el('span', { className: 'result__body' }, [el('span', { className: 'result__name', text: place.label })]),
        ]);
        button.addEventListener('click', () => {
          searchResultsEl.hidden = true;
          setPoint(place.lat, place.lng, shortLabel(place.label), 'search');
        });
        return el('li', {}, [button]);
      })));
    }
    if (data.geocoder_error) {
      nodes.push(el('p', { className: 'hint', text: 'La búsqueda de direcciones no está disponible ahora. Inténtalo más tarde.' }));
    }

    const total = data.entities.length + data.places.length;
    if (!total) {
      searchResultsEl.hidden = true;
      setStatus(`No se han encontrado resultados para «${query}».`, true);
      return;
    }

    // Typed an address (no entity matched): go straight to the best place.
    if (!data.entities.length && data.places.length) {
      setPoint(data.places[0].lat, data.places[0].lng, shortLabel(data.places[0].label), 'search');
      if (data.places.length === 1) {
        searchResultsEl.hidden = true;
        return;
      }
      $('search-results-title').textContent = 'Otras coincidencias';
    } else {
      $('search-results-title').textContent = 'Resultados de la búsqueda';
      setStatus(`${total} resultados para «${query}».`);
    }
    searchResultsBody.replaceChildren(...nodes);
    searchResultsEl.hidden = false;
  }

  function shortLabel(label) {
    return label.split(',').slice(0, 2).join(',').trim();
  }

  // ------------------------------------------------------------ detail
  function showDetail(visible) {
    detailEl.hidden = !visible;
    resultsEl.hidden = visible;
  }

  async function openEntity(id, { fly = false, data = null } = {}) {
    highlight(id);
    const known = data || features.get(id);
    if (fly && known) moveTo([known.latitude, known.longitude], Math.max(map.getZoom(), 16));

    if (!detailCache.has(id)) {
      detailEl.replaceChildren(el('p', { text: 'Cargando la ficha…' }));
      showDetail(true);
      try {
        detailCache.set(id, await getJSON(urls.detail(id)));
      } catch (error) {
        detailEl.replaceChildren(backButton(id), el('p', { text: 'No se ha podido cargar la ficha.' }));
        return;
      }
    }
    if (selectedId === id) renderDetail(detailCache.get(id));
  }

  function backButton(id) {
    const button = el('button', { className: 'link-btn back', attrs: { type: 'button' } }, [icon('back'), 'Volver a la lista']);
    button.addEventListener('click', () => {
      showDetail(false);
      (resultsListEl.querySelector(`.result[data-id="${id}"]`) || resultsEl).focus();
    });
    return button;
  }

  function definitionList(pairs) {
    const dl = el('dl');
    for (const [key, value] of pairs) {
      if (value === null || value === undefined || value === '') continue;
      dl.append(el('dt', { text: LABELS[key] || key }), el('dd', { text: value }));
    }
    return dl;
  }

  function renderDetail(entity) {
    const title = el('h2', { text: entity.name, attrs: { id: 'detail-title', tabindex: '-1' } });
    const nodes = [backButton(entity.id), title];

    const address = [entity.address, [entity.postal_code, entity.city].filter(Boolean).join(' ')].filter(Boolean).join('\n');
    if (address) nodes.push(el('p', { className: 'address', text: address }));
    if (point) {
      nodes.push(el('p', { className: 'result__distance', text: `A ${formatDistance(distanceM(point.lat, point.lng, entity.latitude, entity.longitude))} ${pointPhrase()}` }));
    }
    if (entity.how_to_get_there) nodes.push(definitionList([['how_to_get_there', entity.how_to_get_there]]));
    if (entity.google_maps_url && /^https?:\/\//.test(entity.google_maps_url)) {
      const link = el('a', { className: 'external', attrs: { href: entity.google_maps_url, target: '_blank', rel: 'noopener noreferrer' } }, [
        'Cómo llegar (Google Maps)', icon('external'), el('span', { className: 'visually-hidden', text: '(se abre en una pestaña nueva)' }),
      ]);
      nodes.push(el('p', {}, [link]));
    }

    if (!entity.services.length) nodes.push(el('p', { text: 'No hay servicios registrados.' }));
    // (rendered in the same order as the filters)
    const services = [...entity.services].sort(
      (a, b) => CATEGORY_ORDER.indexOf(a.category) - CATEGORY_ORDER.indexOf(b.category),
    );
    for (const service of services) {
      const heading = el('h3', {}, [
        el('span', { className: `service-icon cat-${service.category}`, attrs: { 'aria-hidden': 'true' } }, [icon(service.category)]),
        service.label,
        el('span', { className: `badge ${service.access}`, text: service.access_label }),
      ]);
      const pairs = Object.keys(LABELS).filter((key) => key in service).map((key) => [key, service[key]]);
      for (const [key, value] of Object.entries(service.details || {})) {
        if (key !== 'locations') pairs.push([key, value]);
      }
      const block = el('section', { className: 'service-block' }, [heading, definitionList(pairs)]);
      for (const location of (service.details || {}).locations || []) {
        block.append(definitionList(['address', 'how_to_get_there', 'schedule', 'notes'].map((key) => [key, location[key]])));
      }
      nodes.push(block);
    }
    if (entity.updated_at) {
      nodes.push(el('p', { className: 'hint', text: `Última actualización: ${new Date(entity.updated_at).toLocaleDateString('es')}` }));
    }

    detailEl.replaceChildren(...nodes);
    showDetail(true);
    title.focus({ preventScroll: true });
    // Scroll only the sidebar (scrollIntoView would also move the page on mobile).
    sidebarEl.scrollTo({ top: detailEl.offsetTop - 8, behavior: REDUCED_MOTION ? 'auto' : 'smooth' });
  }

  // ------------------------------------------------------------ filters
  function onFiltersChanged() {
    clearFiltersBtn.hidden = !selectedServices().length;
    clearMarkers();
    scheduleLoad();
    if (point) loadNearby();
  }

  filterInputs.forEach((input) => input.addEventListener('change', onFiltersChanged));
  clearFiltersBtn.addEventListener('click', () => {
    filterInputs.forEach((input) => { input.checked = false; });
    onFiltersChanged();
    filterInputs[0].focus();
  });
  // The skip link targets the result list: make sure it is expanded.
  document.querySelector('.skip-link').addEventListener('click', () => {
    showDetail(false);
    resultsDetails.open = true;
  });
  document.querySelectorAll('[data-close]').forEach((button) => {
    button.addEventListener('click', () => {
      $(button.dataset.close).hidden = true;
      searchInput.focus();
    });
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && picking) {
      cancelPick();
      setStatus('');
      pickBtn.focus();
      return;
    }
    if (event.key === 'Escape' && !detailEl.hidden) {
      showDetail(false);
      resultsEl.focus();
    }
  });

  // ------------------------------------------------------------ print
  // Opens a printable sheet of the current selection: the chosen point and
  // radius (or the visible area) with the active filters.
  $('print-selection-btn').addEventListener('click', () => {
    const params = new URLSearchParams();
    if (point) {
      // The user's own position stays rounded (~100 m), like everywhere else.
      const decimals = point.kind === 'geo' ? 3 : 5;
      params.set('lat', point.lat.toFixed(decimals));
      params.set('lng', point.lng.toFixed(decimals));
      params.set('radius', String(currentRadius()));
      params.set('label', point.kind === 'geo' ? 'tu ubicación' : point.kind === 'pick' ? 'el punto elegido' : point.label);
    } else {
      const view = map.getBounds();
      params.set('bbox', [view.getWest(), view.getSouth(), view.getEast(), view.getNorth()].map((n) => n.toFixed(5)).join(','));
    }
    const services = selectedServices();
    if (services.length) params.set('services', services.join(','));
    window.open(`${mapEl.dataset.printUrl}?${params}`, '_blank', 'noopener');
  });

  // ------------------------------------------------------------ start
  map.on('moveend', scheduleLoad);
  loadVisible();
})();
