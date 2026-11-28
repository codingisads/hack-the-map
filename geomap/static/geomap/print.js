/* Static maps for the printable pages.
 *
 * Draws numbered markers (number + service icons) whose numbers match the
 * printed cards, waits until every map tile has loaded and then opens the
 * browser's print dialog ("Save as PDF" or print). Add ?autoprint=0 to the
 * URL to only preview.
 */
(function () {
  'use strict';

  const config = JSON.parse(document.getElementById('print-config').textContent);
  const printBtn = document.getElementById('print-btn');
  const statusEl = document.getElementById('print-status');
  const autoPrint = new URLSearchParams(window.location.search).get('autoprint') !== '0';
  const TILE_TIMEOUT_MS = 12000;
  const tileLayers = [];

  function svgIcon(category) {
    return `<svg class="icon" aria-hidden="true"><use href="#icon-${category}"></use></svg>`;
  }

  function markerIcon(marker) {
    const services = marker.services.map((c) => `<span class="pm__svc cat-${c}">${svgIcon(c)}</span>`).join('');
    return L.divIcon({
      className: 'pm',
      html: `<span class="pm__box"><span class="pm__num">${marker.n}</span>${services}</span>`,
      iconSize: null,
      iconAnchor: [0, 0],
    });
  }

  // ---------------------------------------------------------- layout
  // Several entities share an address, so labels would hide each other.
  // Each label (measured once drawn) goes to the closest free spot around
  // its point, inside the map, with a leader line when it had to move.
  const GAP = 3;

  function candidateOffsets(width, height) {
    const offsets = [];
    for (let row = -10; row <= 10; row++) {
      for (let col = -3; col <= 3; col++) {
        offsets.push([col * (width + GAP), row * (height + GAP)]);
      }
    }
    return offsets.sort((a, b) => Math.hypot(...a) - Math.hypot(...b));
  }

  function overlaps(a, b) {
    return !(a.x2 + GAP <= b.x1 || a.x1 >= b.x2 + GAP || a.y2 + GAP <= b.y1 || a.y1 >= b.y2 + GAP);
  }

  function layout(map, items) {
    const placed = [];
    const size = map.getSize();
    const fits = (box) => box.x1 >= 2 && box.y1 >= 2 && box.x2 <= size.x - 2 && box.y2 <= size.y - 14;  // keep clear of the attribution
    for (const item of [...items].sort((a, b) => a.marker.n - b.marker.n)) {
      const point = map.latLngToContainerPoint([item.marker.lat, item.marker.lng]);
      const { width, height } = item;
      const boxAt = ([dx, dy]) => ({
        x1: point.x + dx - width / 2, x2: point.x + dx + width / 2,
        y1: point.y + dy - height / 2, y2: point.y + dy + height / 2,
      });
      const free = (o) => !placed.some((box) => overlaps(boxAt(o), box));
      const candidates = candidateOffsets(width, height);
      const offset = candidates.find((o) => free(o) && fits(boxAt(o))) || candidates.find(free) || [0, 0];
      placed.push(boxAt(offset));
      Object.assign(item, { point, dx: offset[0], dy: offset[1] });
    }
    return items;
  }

  function staticMap(element) {
    const map = L.map(element, {
      zoomControl: false,
      dragging: false,
      touchZoom: false,
      scrollWheelZoom: false,
      doubleClickZoom: false,
      boxZoom: false,
      keyboard: false,
      zoomSnap: 0.1,
      fadeAnimation: false,
      zoomAnimation: false,
      markerZoomAnimation: false,
    });
    const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      referrerPolicy: 'strict-origin-when-cross-origin',
      attribution: '&copy; OpenStreetMap',
    });
    tileLayers.push(tiles);
    return { map, tiles };
  }

  function addMarkers(map, markers) {
    // Call after the map has its final view: positions are measured in pixels.
    // 1) draw every label where its point is, 2) measure, 3) move overlapping ones.
    const items = markers.map((marker) => {
      const layer = L.marker([marker.lat, marker.lng], {
        icon: markerIcon(marker), interactive: false, keyboard: false,
      }).addTo(map);
      const box = layer.getElement().querySelector('.pm__box');
      return { marker, box, width: box.offsetWidth, height: box.offsetHeight };
    });
    for (const { marker, box, point, dx, dy } of layout(map, items)) {
      if (!dx && !dy) continue;
      box.style.transform = `translate(calc(-50% + ${dx}px), calc(-50% + ${dy}px))`;
      const labelAt = map.containerPointToLatLng([point.x + dx, point.y + dy]);
      L.polyline([[marker.lat, marker.lng], labelAt], { color: '#1f2933', weight: 1, interactive: false }).addTo(map);
      L.circleMarker([marker.lat, marker.lng], {
        radius: 2.5, color: '#1f2933', weight: 1, fillColor: '#1f2933', fillOpacity: 1, interactive: false,
      }).addTo(map);
    }
  }

  function toBounds([south, west, north, east]) {
    return L.latLngBounds([[south, west], [north, east]]);
  }

  // ---------------------------------------------------------- selection
  function drawSelection() {
    const element = document.getElementById('print-map');
    if (!element) return;
    const { map, tiles } = staticMap(element);
    let bounds;
    if (config.point) {
      const { lat, lng, radius } = config.point;
      map.setView([lat, lng], 15);
      const circle = L.circle([lat, lng], {
        radius, color: '#8a2003', weight: 2, dashArray: '6 6', fillOpacity: 0.05, interactive: false,
      }).addTo(map);
      L.marker([lat, lng], {
        icon: L.divIcon({ className: 'point-label', html: '<span></span>', iconSize: null, iconAnchor: [0, 0] }),
        interactive: false, keyboard: false, zIndexOffset: 1000,
      }).addTo(map);
      bounds = circle.getBounds();
    } else if (config.bounds) {
      bounds = toBounds(config.bounds);
    } else if (config.markers.length) {
      bounds = L.latLngBounds(config.markers.map((m) => [m.lat, m.lng]));
    }
    map.fitBounds(bounds, { padding: [20, 20] });
    addMarkers(map, config.markers);
    tiles.addTo(map);
  }

  // ---------------------------------------------------------- poster
  function drawPoster() {
    const mainElement = document.getElementById('poster-map');
    if (!mainElement) return;

    // One map of the whole city, like the paper guide (no zoomed inset).
    const main = staticMap(mainElement);
    main.map.fitBounds(toBounds(config.bounds), { padding: [0, 0] });
    addMarkers(main.map, config.markers);
    main.tiles.addTo(main.map);
  }

  // ---------------------------------------------------------- print
  function tilesLoaded(layer) {
    return new Promise((resolve) => {
      if (layer.isLoading && !layer.isLoading()) resolve();
      layer.once('load', resolve);
      setTimeout(resolve, TILE_TIMEOUT_MS);  // print anyway if a tile hangs
    });
  }

  drawSelection();
  drawPoster();

  // Poster: tell whoever prepares it whether the back fits on one side.
  function reportPosterFit() {
    const fitEl = document.getElementById('poster-fit');
    const front = document.querySelector('.sheet--front');
    const back = document.querySelector('.sheet--back');
    const marked = Number(fitEl && fitEl.dataset.marked);
    if (!fitEl || !front || !back || !marked) return;
    const pages = back.getBoundingClientRect().height / front.getBoundingClientRect().height;
    const fits = pages <= 1.01;
    fitEl.classList.toggle('is-ok', fits);
    fitEl.classList.toggle('is-over', !fits);
    fitEl.textContent = fits
      ? `${marked} entidades marcadas: el reverso cabe en una cara.`
      : `${marked} entidades marcadas: el reverso ocupa ${pages.toFixed(1).replace('.', ',')} caras. `
        + 'Desmarca algunas en el backoffice («Sale en la guía impresa») para que quepa.';
  }
  reportPosterFit();

  printBtn.addEventListener('click', () => window.print());
  Promise.all(tileLayers.map(tilesLoaded)).then(() => {
    printBtn.disabled = false;
    statusEl.textContent = 'Listo. En el diálogo de impresión puedes elegir «Guardar como PDF» o imprimir.';
    if (autoPrint) setTimeout(() => window.print(), 400);
  });
})();
