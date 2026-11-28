/* Interactive map of entities.
 *
 * Data loading strategy (no "load everything" request):
 * - Only the entities inside the visible area (+ a margin) are requested,
 *   after the map stops moving (debounced), and in-flight requests are
 *   cancelled when the view changes again.
 * - If the area already loaded covers the new view, nothing is requested.
 * - The server caps each response; when it is truncated we ask to zoom in.
 * - Entity details are fetched only when a marker is clicked, and cached.
 */
(function () {
  'use strict';

  const DEBOUNCE_MS = 250;
  const PADDING = 0.25; // extra area loaded around the view, so small pans are free

  const LABELS = {
    referral_required: 'Derivació obligatòria',
    schedule: 'Horari',
    appointment: 'Cita prèvia',
    appointment_how: 'Com es demana cita',
    women_service: 'Servei per a dones',
    women_schedule: 'Horari per a dones',
    pets: 'Animals de companyia',
    pets_schedule: 'Horari amb animals',
    observations: 'Observacions',
    waiting_list: "Llista d'espera",
    meals: 'Àpats',
    food_type: 'Tipus de menjar',
    take_away: 'Per emportar / dins',
    service_types: 'Tipus de servei',
    description: 'Descripció',
    requirements: 'Requisits',
    consumption_room: 'Sala de consum',
    health_card_required: 'Cal targeta sanitària',
    address: 'Adreça',
    how_to_get_there: 'Com arribar',
    notes: 'Altres',
  };

  const mapEl = document.getElementById('map');
  const statusEl = document.getElementById('status');
  const detailEl = document.getElementById('detail');
  const config = JSON.parse(document.getElementById('map-config').textContent);
  const entitiesUrl = mapEl.dataset.entitiesUrl;
  const detailUrl = (id) => mapEl.dataset.detailUrl.replace(/0\/$/, `${id}/`);

  const map = L.map(mapEl, { preferCanvas: true }).setView(config.center, config.zoom);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    // OSM blocks browser tile requests without a Referer, and Django sends
    // "Referrer-Policy: same-origin" for the whole site. Send only our origin.
    referrerPolicy: 'strict-origin-when-cross-origin',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);

  const markers = new Map();      // entity id -> marker
  const detailCache = new Map();  // entity id -> detail JSON
  let loaded = null;              // { bounds, services, truncated }
  let controller = null;
  let timer = null;
  let selectedId = null;

  // ---------------------------------------------------------------- filters
  function selectedServices() {
    return Array.from(document.querySelectorAll('input[name="service"]:checked'))
      .map((input) => input.value)
      .sort()
      .join(',');
  }

  document.querySelectorAll('input[name="service"]').forEach((input) => {
    input.addEventListener('change', () => {
      loaded = null; // different result set: reload the view
      scheduleLoad();
    });
  });

  // ---------------------------------------------------------------- loading
  function scheduleLoad() {
    clearTimeout(timer);
    timer = setTimeout(loadVisible, DEBOUNCE_MS);
  }

  function alreadyLoaded(view, services) {
    return loaded && !loaded.truncated && loaded.services === services && loaded.bounds.contains(view);
  }

  async function loadVisible() {
    const view = map.getBounds();
    const services = selectedServices();
    if (alreadyLoaded(view, services)) return;

    const area = view.pad(PADDING);
    const params = new URLSearchParams({
      bbox: [area.getWest(), area.getSouth(), area.getEast(), area.getNorth()]
        .map((n) => n.toFixed(5)).join(','),
    });
    if (services) params.set('services', services);

    if (controller) controller.abort();
    controller = new AbortController();
    setStatus('Carregant…');

    try {
      const response = await fetch(`${entitiesUrl}?${params}`, { signal: controller.signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      syncMarkers(data.features);
      loaded = { bounds: area, services, truncated: data.truncated };
      if (data.truncated) {
        setStatus(`Es mostren els primers ${data.limit} recursos. Apropa't per veure'ls tots.`, true);
      } else {
        setStatus(`${data.features.length} recursos en aquesta zona.`);
      }
    } catch (error) {
      if (error.name === 'AbortError') return;
      setStatus("No s'han pogut carregar els recursos.", true);
      console.error(error);
    }
  }

  function syncMarkers(features) {
    const keep = new Set();
    for (const feature of features) {
      const id = feature.properties.id;
      keep.add(id);
      if (markers.has(id)) continue;
      const [lng, lat] = feature.geometry.coordinates;
      const marker = L.circleMarker([lat, lng], markerStyle(id === selectedId))
        .bindTooltip(feature.properties.name)
        .on('click', () => selectEntity(id))
        .addTo(map);
      markers.set(id, marker);
    }
    // Drop markers outside the loaded area to keep the map light.
    for (const [id, marker] of markers) {
      if (!keep.has(id)) {
        marker.remove();
        markers.delete(id);
      }
    }
  }

  function markerStyle(selected) {
    return selected
      ? { radius: 9, color: '#8d2b0b', weight: 3, fillColor: '#f9703e', fillOpacity: 0.95 }
      : { radius: 7, color: '#0b4f71', weight: 2, fillColor: '#2bb0ed', fillOpacity: 0.85 };
  }

  function setStatus(text, warning = false) {
    statusEl.textContent = text;
    statusEl.classList.toggle('warning', warning);
  }

  // ---------------------------------------------------------------- detail
  async function selectEntity(id) {
    if (selectedId !== null && markers.has(selectedId)) markers.get(selectedId).setStyle(markerStyle(false));
    selectedId = id;
    if (markers.has(id)) markers.get(id).setStyle(markerStyle(true));

    if (!detailCache.has(id)) {
      detailEl.hidden = false;
      detailEl.replaceChildren(el('p', 'Carregant…'));
      try {
        const response = await fetch(detailUrl(id));
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        detailCache.set(id, await response.json());
      } catch (error) {
        detailEl.replaceChildren(el('p', "No s'ha pogut carregar la fitxa."));
        return;
      }
    }
    if (selectedId === id) renderDetail(detailCache.get(id));
  }

  // Builds DOM nodes with textContent only (data comes from a public form).
  function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function definitionList(pairs) {
    const dl = el('dl');
    for (const [key, value] of pairs) {
      if (value === null || value === undefined || value === '') continue;
      dl.append(el('dt', LABELS[key] || key), el('dd', value));
    }
    return dl;
  }

  function renderDetail(entity) {
    const nodes = [el('h2', entity.name)];
    const address = [entity.address, [entity.postal_code, entity.city].filter(Boolean).join(' ')]
      .filter(Boolean).join('\n');
    if (address) nodes.push(el('p', address, 'address'));
    if (entity.how_to_get_there) nodes.push(definitionList([['how_to_get_there', entity.how_to_get_there]]));
    if (entity.google_maps_url && /^https?:\/\//.test(entity.google_maps_url)) {
      const link = el('a', 'Obrir a Google Maps');
      link.href = entity.google_maps_url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      const paragraph = el('p');
      paragraph.append(link);
      nodes.push(paragraph);
    }

    if (!entity.services.length) nodes.push(el('p', 'No hi ha serveis registrats.'));
    for (const service of entity.services) {
      const section = el('section', null, 'service');
      const title = el('h3', service.label);
      title.append(el('span', service.access_label, `badge ${service.access}`));
      section.append(title);

      const pairs = Object.keys(LABELS)
        .filter((key) => key in service && key !== 'details')
        .map((key) => [key, service[key]]);
      const details = service.details || {};
      for (const [key, value] of Object.entries(details)) {
        if (key !== 'locations') pairs.push([key, value]);
      }
      section.append(definitionList(pairs));

      for (const location of details.locations || []) {
        section.append(definitionList(
          ['address', 'how_to_get_there', 'schedule', 'notes'].map((key) => [key, location[key]]),
        ));
      }
      nodes.push(section);
    }
    if (entity.updated_at) {
      nodes.push(el('p', `Darrera actualització: ${new Date(entity.updated_at).toLocaleDateString('ca')}`, 'status'));
    }
    detailEl.replaceChildren(...nodes);
    detailEl.hidden = false;
    detailEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  // ---------------------------------------------------------------- start
  map.on('moveend', scheduleLoad);
  loadVisible();
})();
