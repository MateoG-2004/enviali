(function () {
  var OSM_TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
  var TILE_ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';
  var routeCache = new Map();
  var instances = new Map();

  function currentTheme() {
    return document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  }

  function reducedMotion() {
    return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  function haversineKm(a, b) {
    var R = 6371;
    var dLat = ((b[0] - a[0]) * Math.PI) / 180;
    var dLng = ((b[1] - a[1]) * Math.PI) / 180;
    var lat1 = (a[0] * Math.PI) / 180;
    var lat2 = (b[0] * Math.PI) / 180;
    var h =
      Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * R * Math.atan2(Math.sqrt(h), Math.sqrt(1 - h));
  }

  function totalDistanceKm(points) {
    var sum = 0;
    for (var i = 1; i < points.length; i++) {
      sum += haversineKm(points[i - 1], points[i]);
    }
    return sum;
  }

  function interpolateFallback(waypoints) {
    if (!waypoints || waypoints.length < 2) return waypoints || [];
    var out = [];
    for (var i = 0; i < waypoints.length - 1; i++) {
      var p1 = waypoints[i];
      var p2 = waypoints[i + 1];
      var steps = 16;
      for (var s = 0; s < steps; s++) {
        var t = s / steps;
        var arc = Math.sin(t * Math.PI) * 0.004;
        out.push([
          p1[0] + (p2[0] - p1[0]) * t + arc,
          p1[1] + (p2[1] - p1[1]) * t - arc * 0.6,
        ]);
      }
    }
    out.push(waypoints[waypoints.length - 1]);
    return out;
  }

  function fetchOsrmRoute(waypoints) {
    if (!waypoints || waypoints.length < 2) {
      return Promise.resolve(waypoints || []);
    }
    var key = waypoints.map(function (p) { return p[0].toFixed(4) + ',' + p[1].toFixed(4); }).join(';');
    if (routeCache.has(key)) {
      return Promise.resolve(routeCache.get(key));
    }

    var coordStr = waypoints.map(function (p) { return p[1].toFixed(5) + ',' + p[0].toFixed(5); }).join(';');
    var url = 'https://router.project-osrm.org/route/v1/driving/' + coordStr + '?overview=full&geometries=geojson';

    var controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, 3500) : null;

    return fetch(url, controller ? { signal: controller.signal } : {})
      .then(function (resp) {
        if (!resp.ok) throw new Error('OSRM ' + resp.status);
        return resp.json();
      })
      .then(function (json) {
        if (timer) clearTimeout(timer);
        var coords =
          json &&
          json.routes &&
          json.routes[0] &&
          json.routes[0].geometry &&
          json.routes[0].geometry.coordinates;
        if (!Array.isArray(coords) || coords.length < 2) {
          throw new Error('Empty OSRM geometry');
        }
        var latLngs = coords.map(function (c) { return [c[1], c[0]]; });
        routeCache.set(key, latLngs);
        return latLngs;
      })
      .catch(function () {
        if (timer) clearTimeout(timer);
        var fb = interpolateFallback(waypoints);
        routeCache.set(key, fb);
        return fb;
      });
  }

  function pointAtFraction(points, frac) {
    if (!points || !points.length) return { pos: [-34.6037, -58.3816], splitIdx: 0 };
    if (points.length === 1 || frac <= 0) return { pos: points[0], splitIdx: 0 };
    if (frac >= 1) return { pos: points[points.length - 1], splitIdx: points.length - 1 };

    var total = totalDistanceKm(points);
    if (total <= 0) return { pos: points[0], splitIdx: 0 };

    var target = total * frac;
    var acc = 0;
    for (var i = 1; i < points.length; i++) {
      var seg = haversineKm(points[i - 1], points[i]);
      if (acc + seg >= target && seg > 0) {
        var localT = (target - acc) / seg;
        return {
          pos: [
            points[i - 1][0] + (points[i][0] - points[i - 1][0]) * localT,
            points[i - 1][1] + (points[i][1] - points[i - 1][1]) * localT,
          ],
          splitIdx: i,
        };
      }
      acc += seg;
    }
    return { pos: points[points.length - 1], splitIdx: points.length - 1 };
  }

  function stageLabelForProgress(pct, mode) {
    if (mode === 'driver') {
      return pct >= 98 ? 'Parada completada' : 'En ruta';
    }
    if (pct < 25) return 'Creado';
    if (pct < 55) return 'Despachado';
    if (pct < 96) return 'En tránsito';
    return 'Entregado';
  }

  function createPinIcon(label, variant) {
    var L = window.L;
    var cls = 'enviali-pin' + (variant ? ' is-' + variant : '');
    return L.divIcon({
      className: 'enviali-pin-wrap',
      html: '<div class="' + cls + '" title="' + label.replace(/"/g, '&quot;') + '"><span></span></div>',
      iconSize: [18, 18],
      iconAnchor: [9, 9],
    });
  }

  function createVehicleIcon() {
    var L = window.L;
    return L.divIcon({
      className: 'enviali-vehicle-wrap',
      html:
        '<div class="enviali-vehicle" aria-label="Unidad en ruta">' +
        '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
        '<rect x="2" y="6" width="12" height="10" rx="1"/><path d="M14 9H19L22 12.5V16H14"/><circle cx="6.5" cy="17.5" r="2"/><circle cx="17.5" cy="17.5" r="2"/>' +
        '</svg></div>',
      iconSize: [28, 28],
      iconAnchor: [14, 14],
    });
  }

  function readCssVar(name, fallback) {
    var val = getComputedStyle(document.documentElement).getPropertyValue(name);
    return val && val.trim() ? val.trim() : fallback;
  }

  function mountMap(container) {
    if (!container || instances.has(container)) return;
    var raw = container.getAttribute('data-map-config');
    if (!raw) return;

    var config;
    try {
      config = JSON.parse(raw);
    } catch (_e) {
      return;
    }

    var canvas = container.querySelector('.enviali-map-canvas');
    if (!canvas) return;

    if (!window.L) {
      canvas.innerHTML =
        '<div class="map-fallback-msg">Mapa interactivo disponible con conexión al CDN de Leaflet.</div>';
      return;
    }

    var L = window.L;
    var map = L.map(canvas, {
      zoomControl: false,
      attributionControl: true,
      scrollWheelZoom: false,
    }).setView([-34.6037, -58.3816], 12);
    L.control.zoom({ position: 'topright' }).addTo(map);

    var tileLayer = L.tileLayer(OSM_TILE_URL, {
      attribution: TILE_ATTR,
      maxZoom: 19,
    }).addTo(map);

    var state = {
      map: map,
      tileLayer: tileLayer,
      config: config,
      routePoints: [],
      totalKm: 0,
      baseProgress: Number(config.progress || 18),
      simProgress: Number(config.progress || 18),
      checkpointIdx: Number(config.current_checkpoint || 0),
      baseCheckpointIdx: Number(config.current_checkpoint || 0),
      checkpoints: Array.isArray(config.checkpoints) ? config.checkpoints : [],
      playing: false,
      speed: 2,
      rafId: null,
      checkpointTimer: null,
      lastTs: 0,
      activeStopCode: config.stops && config.stops[0] ? config.stops[0].tracking_code : null,
      layers: {
        baseLine: null,
        doneLine: null,
        vehicle: null,
        privacyCircle: null,
        markers: [],
      },
    };

    var playBtn = container.querySelector('[data-map-play]');
    var resetBtn = container.querySelector('[data-map-reset]');
    var scrubber = container.querySelector('[data-map-scrubber]');
    var telemetryEl = container.querySelector('[data-map-telemetry]');
    var speedBtns = Array.from(container.querySelectorAll('[data-map-speed]'));

    function clearRouteLayers() {
      ['baseLine', 'doneLine', 'vehicle', 'privacyCircle'].forEach(function (k) {
        if (state.layers[k]) {
          map.removeLayer(state.layers[k]);
          state.layers[k] = null;
        }
      });
      state.layers.markers.forEach(function (m) { map.removeLayer(m); });
      state.layers.markers = [];
    }

    function approxStageLabel(idx, total) {
      if (idx <= 0) return 'Creado';
      if (idx === 1) return 'Despachado';
      if (idx < total - 1) return 'En tránsito';
      return 'Entregado';
    }

    function jitteredPoint(pt) {
      var jLat = (Math.random() - 0.5) * 0.007;
      var jLng = (Math.random() - 0.5) * 0.007;
      return [pt[0] + jLat, pt[1] + jLng];
    }

    function applyCheckpoint(idx) {
      var total = state.checkpoints.length;
      if (!total) return;
      var clamped = Math.max(0, Math.min(total - 1, idx));
      state.checkpointIdx = clamped;
      var pct = total > 1 ? Math.round((clamped / (total - 1)) * 100) : 0;
      state.simProgress = pct;
      if (scrubber) scrubber.value = String(pct);

      var pos = jitteredPoint(state.checkpoints[clamped]);
      if (state.layers.vehicle) state.layers.vehicle.setLatLng(pos);
      if (state.layers.privacyCircle) state.layers.privacyCircle.setLatLng(pos);
      if (telemetryEl) {
        telemetryEl.textContent =
          'Checkpoint ' + (clamped + 1) + '/' + total + ' · Zona aproximada · ' + approxStageLabel(clamped, total);
      }
    }

    function updateTelemetry(pct) {
      if (!telemetryEl) return;
      var remainingKm = Math.max(0, state.totalKm * (1 - pct / 100));
      var etaMin = Math.max(0, Math.round((remainingKm / 34) * 60));
      var stage = stageLabelForProgress(pct, config.mode);
      var kmText = remainingKm < 10 ? remainingKm.toFixed(1).replace('.', ',') : Math.round(remainingKm).toString();
      telemetryEl.textContent = kmText + ' km restantes · ETA ' + etaMin + ' min · ' + stage;
    }

    function applyProgress(pct) {
      if (config.mode === 'approx') {
        var total = state.checkpoints.length;
        if (total > 1) {
          var targetIdx = Math.round((Math.max(0, Math.min(100, pct)) / 100) * (total - 1));
          applyCheckpoint(targetIdx);
        }
        return;
      }

      state.simProgress = Math.max(0, Math.min(100, pct));
      if (scrubber) scrubber.value = String(Math.round(state.simProgress));

      if (state.routePoints.length >= 2) {
        var res = pointAtFraction(state.routePoints, state.simProgress / 100);
        if (state.layers.vehicle) {
          state.layers.vehicle.setLatLng(res.pos);
        }
        if (state.layers.doneLine) {
          var donePts = state.routePoints.slice(0, res.splitIdx).concat([res.pos]);
          state.layers.doneLine.setLatLngs(donePts);
        }
      }
      updateTelemetry(state.simProgress);
    }

    function stopPlay() {
      state.playing = false;
      if (state.rafId) {
        cancelAnimationFrame(state.rafId);
        state.rafId = null;
      }
      if (state.checkpointTimer) {
        clearInterval(state.checkpointTimer);
        state.checkpointTimer = null;
      }
      if (playBtn) {
        playBtn.setAttribute('aria-pressed', 'false');
        playBtn.textContent = 'Simular';
      }
    }

    function tick(ts) {
      if (!state.playing) return;
      if (!state.lastTs) state.lastTs = ts;
      var dt = Math.min(100, ts - state.lastTs);
      state.lastTs = ts;

      var factor = reducedMotion() ? 0.5 : 1;
      var delta = (dt / 1000) * 6.5 * state.speed * factor;
      var next = state.simProgress + delta;
      if (next >= 100) {
        applyProgress(100);
        stopPlay();
        return;
      }
      applyProgress(next);
      state.rafId = requestAnimationFrame(tick);
    }

    function startCheckpointInterval() {
      if (state.checkpointTimer) clearInterval(state.checkpointTimer);
      var intervalMs = Math.max(550, Math.round(2400 / state.speed));
      state.checkpointTimer = setInterval(function () {
        if (!state.playing) return;
        var nextIdx = state.checkpointIdx + 1;
        if (nextIdx >= state.checkpoints.length) {
          stopPlay();
          return;
        }
        applyCheckpoint(nextIdx);
      }, intervalMs);
    }

    function startPlay() {
      if (config.mode === 'approx') {
        if (state.checkpointIdx >= state.checkpoints.length - 1) {
          applyCheckpoint(0);
        }
        state.playing = true;
        if (playBtn) {
          playBtn.setAttribute('aria-pressed', 'true');
          playBtn.textContent = 'Pausar';
        }
        startCheckpointInterval();
        return;
      }

      if (state.simProgress >= 100) state.simProgress = 0;
      state.playing = true;
      state.lastTs = 0;
      if (playBtn) {
        playBtn.setAttribute('aria-pressed', 'true');
        playBtn.textContent = 'Pausar';
      }
      state.rafId = requestAnimationFrame(tick);
    }

    function renderWaypoints(waypoints, mode, meta) {
      clearRouteLayers();
      var routeColor = readCssVar('--map-route', '#0EA5E9');
      var mutedColor = readCssVar('--map-route-muted', 'rgba(14,165,233,0.35)');
      var privFill = readCssVar('--map-privacy-fill', 'rgba(22,101,52,0.12)');
      var privStroke = readCssVar('--map-privacy-stroke', 'rgba(22,101,52,0.45)');

      fetchOsrmRoute(waypoints).then(function (pts) {
        if (!instances.has(container)) return;
        state.routePoints = pts;
        state.totalKm = Math.max(0.8, totalDistanceKm(pts));

        state.layers.baseLine = L.polyline(pts, {
          color: mutedColor,
          weight: 3.5,
          dashArray: '6 6',
          opacity: 0.95,
        }).addTo(map);

        state.layers.doneLine = L.polyline([pts[0]], {
          color: routeColor,
          weight: 4,
          opacity: 1,
        }).addTo(map);

        if (mode === 'approx') {
          var initPos = pointAtFraction(pts, state.baseProgress / 100).pos;
          state.layers.privacyCircle = L.circle(initPos, {
            radius: Number(config.radius_m || 1800),
            color: privStroke,
            weight: 1.5,
            fillColor: privFill,
            fillOpacity: 0.45,
          }).addTo(map);
        } else if (meta && meta.markers) {
          meta.markers.forEach(function (mk) {
            var m = L.marker([mk.lat, mk.lng], { icon: createPinIcon(mk.label, mk.variant) })
              .bindPopup('<strong>' + mk.title + '</strong><br>' + mk.label)
              .addTo(map);
            state.layers.markers.push(m);
          });
        }

        state.layers.vehicle = L.marker(pts[0], { icon: createVehicleIcon(), zIndexOffset: 200 }).addTo(map);
        applyProgress(state.baseProgress);

        var bounds = L.latLngBounds(pts);
        if (state.layers.privacyCircle) {
          bounds.extend(state.layers.privacyCircle.getBounds());
        }
        map.fitBounds(bounds, { padding: [28, 28], maxZoom: mode === 'approx' ? 13 : 14 });
        setTimeout(function () { map.invalidateSize(); }, 80);
      });
    }

    function renderPublicCheckpoints() {
      clearRouteLayers();
      var privFill = readCssVar('--map-privacy-fill', 'rgba(22,101,52,0.14)');
      var privStroke = readCssVar('--map-privacy-stroke', 'rgba(22,101,52,0.55)');
      var o = config.origin_approx;
      var d = config.destination_approx;

      var mOrigin = L.marker([o.lat, o.lng], { icon: createPinIcon(o.label, 'origin') })
        .bindPopup('<strong>Partida aproximada</strong><br>' + o.label)
        .addTo(map);
      var mDest = L.marker([d.lat, d.lng], { icon: createPinIcon(d.label, 'dest') })
        .bindPopup('<strong>Llegada aproximada</strong><br>' + d.label)
        .addTo(map);
      state.layers.markers.push(mOrigin, mDest);

      var initPt = state.checkpoints[state.baseCheckpointIdx] || [o.lat, o.lng];
      var initPos = jitteredPoint(initPt);
      state.layers.privacyCircle = L.circle(initPos, {
        radius: Number(config.radius_m || 1800),
        color: privStroke,
        weight: 1.5,
        fillColor: privFill,
        fillOpacity: 0.45,
      }).addTo(map);
      state.layers.vehicle = L.marker(initPos, { icon: createVehicleIcon(), zIndexOffset: 200 }).addTo(map);

      applyCheckpoint(state.baseCheckpointIdx);

      var fitPts = [[o.lat, o.lng], [d.lat, d.lng]].concat(state.checkpoints);
      var bounds = L.latLngBounds(fitPts);
      var fitOptions = { padding: [30, 30], maxZoom: 13 };
      function syncPublicView() {
        if (!instances.has(container)) return;
        map.invalidateSize(false);
        if (canvas.clientHeight > 0 && canvas.clientWidth > 0) {
          map.fitBounds(bounds, fitOptions);
        }
      }
      syncPublicView();
      setTimeout(syncPublicView, 260);
    }

    function loadCurrentMode(stopCode) {
      stopPlay();
      if (config.mode === 'approx') {
        state.baseCheckpointIdx = Number(config.current_checkpoint || 0);
        renderPublicCheckpoints();
        return;
      }

      if (config.mode === 'exact') {
        state.baseProgress = Number(config.progress || 18);
        var wps = [
          [config.origin.lat, config.origin.lng],
          [config.depot.lat, config.depot.lng],
          [config.destination.lat, config.destination.lng],
        ];
        renderWaypoints(wps, 'exact', {
          markers: [
            { lat: config.origin.lat, lng: config.origin.lng, title: 'Origen', label: config.origin.label, variant: 'origin' },
            { lat: config.depot.lat, lng: config.depot.lng, title: 'Centro de distribución', label: config.depot.label, variant: 'depot' },
            { lat: config.destination.lat, lng: config.destination.lng, title: 'Destino exacto', label: config.destination.label, variant: 'dest' },
          ],
        });
        return;
      }

      if (config.mode === 'driver' && Array.isArray(config.stops) && config.stops.length) {
        var target = config.stops.find(function (s) { return s.tracking_code === stopCode; }) || config.stops[0];
        state.activeStopCode = target.tracking_code;
        state.baseProgress = config.stage === 'DESPACHADO_TIENDA' ? 35 : 65;

        var activeLabelEl = container.querySelector('[data-driver-active-code]');
        if (activeLabelEl) activeLabelEl.textContent = target.tracking_code + ' · ' + target.ultima_ubicacion;

        var leg = config.stage === 'DESPACHADO_TIENDA'
          ? [[target.origin.lat, target.origin.lng], [config.depot.lat, config.depot.lng]]
          : [[config.depot.lat, config.depot.lng], [target.destination.lat, target.destination.lng]];

        var markers = config.stage === 'DESPACHADO_TIENDA'
          ? [
              { lat: target.origin.lat, lng: target.origin.lng, title: 'Retiro', label: target.origin.label, variant: 'origin' },
              { lat: config.depot.lat, lng: config.depot.lng, title: 'Depósito Central', label: config.depot.label, variant: 'depot' },
            ]
          : [
              { lat: config.depot.lat, lng: config.depot.lng, title: 'Depósito Central', label: config.depot.label, variant: 'depot' },
              { lat: target.destination.lat, lng: target.destination.lng, title: 'Entrega final', label: target.destination.label, variant: 'dest' },
            ];

        renderWaypoints(leg, 'driver', { markers: markers });
      }
    }

    state.loadStop = loadCurrentMode;

    if (playBtn) {
      playBtn.addEventListener('click', function () {
        if (state.playing) stopPlay();
        else startPlay();
      });
    }

    if (resetBtn) {
      resetBtn.addEventListener('click', function () {
        stopPlay();
        if (config.mode === 'approx') {
          applyCheckpoint(state.baseCheckpointIdx);
        } else {
          applyProgress(state.baseProgress);
        }
      });
    }

    if (scrubber) {
      scrubber.addEventListener('input', function () {
        stopPlay();
        if (config.mode === 'approx') {
          var total = state.checkpoints.length;
          if (total > 1) {
            var idx = Math.round((Number(scrubber.value || 0) / 100) * (total - 1));
            if (idx !== state.checkpointIdx) {
              applyCheckpoint(idx);
            }
          }
        } else {
          applyProgress(Number(scrubber.value || 0));
        }
      });
    }

    speedBtns.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var sp = Number(btn.getAttribute('data-map-speed') || 2);
        state.speed = sp;
        speedBtns.forEach(function (b) {
          var active = b === btn;
          b.classList.toggle('is-active', active);
          b.setAttribute('aria-pressed', active ? 'true' : 'false');
        });
        if (config.mode === 'approx' && state.playing) {
          startCheckpointInterval();
        }
      });
    });

    instances.set(container, state);
    loadCurrentMode(state.activeStopCode);
  }

  function destroyIn(root) {
    var scope = root || document;
    instances.forEach(function (state, container) {
      if (scope === document || scope.contains(container)) {
        if (state.rafId) cancelAnimationFrame(state.rafId);
        if (state.checkpointTimer) clearInterval(state.checkpointTimer);
        try { state.map.remove(); } catch (_e) {}
        instances.delete(container);
      }
    });
  }

  function mountAll(root) {
    (root || document).querySelectorAll('[data-enviali-map]').forEach(function (el) {
      mountMap(el);
    });
  }

  function focusDriverStop(trackingCode) {
    instances.forEach(function (state) {
      if (state.config && state.config.mode === 'driver' && typeof state.loadStop === 'function') {
        state.loadStop(trackingCode);
      }
    });
  }

  var observer = new MutationObserver(function (mutations) {
    mutations.forEach(function (m) {
      if (m.attributeName === 'data-theme') {
        var routeColor = readCssVar('--map-route', '#0EA5E9');
        var mutedColor = readCssVar('--map-route-muted', 'rgba(14,165,233,0.35)');
        instances.forEach(function (state) {
          if (state.tileLayer) state.tileLayer.redraw();
          if (state.layers.baseLine) state.layers.baseLine.setStyle({ color: mutedColor });
          if (state.layers.doneLine) state.layers.doneLine.setStyle({ color: routeColor });
        });
      }
    });
  });
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

  document.body.addEventListener('htmx:beforeSwap', function (e) {
    if (e.detail && e.detail.target) destroyIn(e.detail.target);
  });

  document.body.addEventListener('htmx:afterSwap', function (e) {
    var target = e.detail && e.detail.target ? e.detail.target : document;
    mountAll(target);
  });

  document.addEventListener('DOMContentLoaded', function () {
    mountAll(document);
  });

  window.EnvialiMap = {
    mountAll: mountAll,
    focusDriverStop: focusDriverStop,
    destroyIn: destroyIn,
  };
})();
