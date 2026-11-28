'use strict';
(() => {
  const CFG = window.IEMLM_CONFIG || {};
  const $ = id => document.getElementById(id);
  const fmt = n => new Intl.NumberFormat('en-GB').format(n);
  const MIN_YEAR = 1976, MAX_YEAR = 2026, PAGE = 24;

  const GENRES = [
    {key: 'death', label: 'Death Metal'},
    {key: 'thrash', label: 'Thrash Metal'},
    {key: 'black', label: 'Black Metal'},
    {key: 'grind', label: 'Grindcore'},
    {key: 'noise', label: 'Noise / Experimental'}
  ];
  const genreKey = g => {
    const s = (g || '').toLowerCase();
    if (s.includes('death')) return 'death';
    if (s.includes('thrash')) return 'thrash';
    if (s.includes('black')) return 'black';
    if (s.includes('grind')) return 'grind';
    if (s.includes('noise') || s.includes('experimental')) return 'noise';
    return null;
  };
  const COLORS = {death: '#951515', thrash: '#838383', black: '#101010', grind: '#d07a1c', noise: '#b7b7b5'};

  const state = {
    concerts: [], from: MIN_YEAR, to: MAX_YEAR, genres: new Set(GENRES.map(g => g.key)),
    q: '', region: '', minConcerts: 1, geo: '', shown: PAGE,
    map: null, layer: null, playTimer: null, years: []
  };

  const norm = s => (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  const fmtDate = iso => { const [y, m, d] = iso.split('-'); return `${d}.${m}.${y}`; };
  const hasCoords = c => typeof c.lat === 'number' && typeof c.lon === 'number';
  const venueKey = c => c.venue_id || `${norm(c.venue)}|${norm(c.city)}`;
  function el(tag, cls, text) { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function safeUrl(u) { return /^https?:\/\//i.test(u || '') ? u : null; }

  /* ---------- filtering ---------- */
  function filteredConcerts() {
    const q = norm(state.q.trim());
    const out = [];
    for (const c of state.concerts) {
      if (c.year < state.from || c.year > state.to) continue;
      if (state.region && c.region !== state.region) continue;
      const perfs = c.performances.filter(p => state.genres.has(p._g));
      if (!perfs.length) continue;
      if (q && !c._hay.includes(q)) continue;
      out.push({...c, performances: perfs});
    }
    return out;
  }
  function groupVenues(list) {
    const venues = new Map();
    for (const c of list) {
      if (!hasCoords(c)) continue;
      const k = venueKey(c);
      if (!venues.has(k)) venues.set(k, {key: k, venue: c.venue, city: c.city, province: c.province, region: c.region, lat: c.lat, lon: c.lon, concerts: [], g: {}});
      const v = venues.get(k);
      v.concerts.push(c);
      for (const p of c.performances) v.g[p._g] = (v.g[p._g] || 0) + 1;
    }
    return [...venues.values()].filter(v => v.concerts.length >= state.minConcerts);
  }

  /* ---------- rendering ---------- */
  function renderStats(list, venues) {
    const perf = list.reduce((n, c) => n + c.performances.length, 0);
    const byG = {}; for (const c of list) for (const p of c.performances) byG[p._g] = (byG[p._g] || 0) + 1;
    const cells = [
      [venues.length, 'Venues on map'], [list.length, 'Concerts'], [perf, 'Performances'],
      ...GENRES.map(g => [byG[g.key] || 0, g.key, 'g-' + g.key])
    ];
    const bar = $('statbar'); bar.replaceChildren();
    for (const [n, label, cls] of cells) { const d = el('div', cls || ''); d.append(el('strong', '', fmt(n)), el('span', '', label)); bar.append(d); }
  }

  function dominant(g) { let best = 'death', n = -1; for (const k in g) if (g[k] > n) { n = g[k]; best = k; } return best; }

  function renderMap(venues) {
    if (!state.map) return;
    state.layer.clearLayers();
    for (const v of venues) {
      const r = 6 + Math.min(18, Math.sqrt(v.concerts.length) * 3.2);
      const m = L.circleMarker([v.lat, v.lon], {
        radius: r, color: '#101010', weight: 1.5, fillColor: COLORS[dominant(v.g)], fillOpacity: .85
      });
      m.bindTooltip(`${v.venue} · ${v.city} — ${v.concerts.length} concert${v.concerts.length > 1 ? 's' : ''}`);
      m.on('click', e => { L.DomEvent.stopPropagation(e); openDrawer(v); });
      m.addTo(state.layer);
    }
  }

  function concertCard(c) {
    const card = el('article', 'concert');
    const row = el('div', 'date-row');
    row.append(el('span', 'event-date', fmtDate(c.date)));
    row.append(el('span', 'place-status' + (hasCoords(c) ? '' : ' unmapped'), hasCoords(c) ? '● On the map' : '◌ Venue not yet geolocated'));
    card.append(row, el('h3', '', c.venue), el('div', 'city', [c.city, c.province, c.region].filter(Boolean).join(' · ')));
    const ul = el('ul', 'lineup');
    for (const p of c.performances) {
      const li = el('li'); const sw = el('span', 'swatch ' + p._g); sw.title = p.genre_secondary || p.genre_primary;
      li.append(sw, document.createTextNode(p.artist)); ul.append(li);
    }
    card.append(ul);
    const src = el('div', 'sources'); const seen = new Set();
    for (const p of c.performances) {
      const u = safeUrl(p.source_url); if (!u || seen.has(u)) continue; seen.add(u);
      const a = el('a', '', `${p.source_name || 'Source'} ↗`); a.href = u; a.target = '_blank'; a.rel = 'noopener noreferrer';
      src.append(a); if (seen.size >= 3) break;
    }
    card.append(src);
    return card;
  }

  function renderList(list) {
    const rows = state.geo === 'unmapped' ? list.filter(c => !hasCoords(c)) : list;
    const sorted = rows.slice().sort((a, b) => b.date.localeCompare(a.date));
    const host = $('concerts'); host.replaceChildren();
    if (!sorted.length) host.append(el('div', 'empty', 'No concerts match the current filters.'));
    for (const c of sorted.slice(0, state.shown)) host.append(concertCard(c));
    const unmapped = list.filter(c => !hasCoords(c)).length;
    $('listStatus').textContent = `${fmt(list.length)} concerts · ${fmt(list.reduce((n, c) => n + c.performances.length, 0))} performances · ${fmt(unmapped)} at venues not yet on the map`;
    $('moreBtn').hidden = sorted.length <= state.shown;
  }

  function openDrawer(v) {
    const body = $('drawerBody'); body.replaceChildren();
    body.append(el('p', 'eyebrow', 'Venue file · verified source record'), el('h2', '', v.venue),
      el('p', 'venue-location', [v.city, v.province, v.region].filter(Boolean).join(' · ')));
    const cnt = el('div', 'drawer-count'); const perf = v.concerts.reduce((n, c) => n + c.performances.length, 0);
    cnt.append(el('strong', '', fmt(v.concerts.length)), el('span', '', `concerts · ${fmt(perf)} performances · ${state.from}—${state.to}`));
    body.append(cnt);
    for (const c of v.concerts.slice().sort((a, b) => b.date.localeCompare(a.date))) body.append(concertCard(c));
    $('drawer').hidden = false; $('drawerClose').focus();
  }

  function syncRangeUi() {
    $('fromYear').value = state.from; $('toYear').value = state.to;
    $('periodLabel').textContent = state.from === state.to ? String(state.from) : `${state.from}—${state.to}`;
    const span = MAX_YEAR - MIN_YEAR, f = $('rangeFill');
    f.style.left = ((state.from - MIN_YEAR) / span * 100) + '%';
    f.style.width = ((state.to - state.from) / span * 100) + '%';
    for (const b of document.querySelectorAll('#presets button[data-from]'))
      b.classList.toggle('active', +b.dataset.from === state.from && +b.dataset.to === state.to);
  }

  function refresh(keepPage) {
    if (!keepPage) state.shown = PAGE;
    syncRangeUi();
    const list = filteredConcerts();
    const venues = groupVenues(list);
    renderStats(list, venues); renderMap(venues); renderList(list);
  }

  /* ---------- controls ---------- */
  function buildGenreToggles() {
    const counts = {}; for (const c of state.concerts) for (const p of c.performances) counts[p._g] = (counts[p._g] || 0) + 1;
    const host = $('genreToggles');
    for (const g of GENRES) {
      const b = el('button'); b.type = 'button'; b.setAttribute('aria-pressed', 'true');
      b.append(el('span', 'swatch ' + g.key), document.createTextNode(g.label), el('span', 'count', fmt(counts[g.key] || 0)));
      b.addEventListener('click', () => {
        if (state.genres.has(g.key)) state.genres.delete(g.key); else state.genres.add(g.key);
        b.setAttribute('aria-pressed', String(state.genres.has(g.key))); refresh();
      });
      host.append(b);
    }
  }

  function bindControls() {
    $('fromYear').addEventListener('input', e => { state.from = Math.min(+e.target.value, state.to); refresh(); });
    $('toYear').addEventListener('input', e => { state.to = Math.max(+e.target.value, state.from); refresh(); });
    for (const b of document.querySelectorAll('#presets button[data-from]'))
      b.addEventListener('click', () => { stopPlay(); state.from = +b.dataset.from; state.to = +b.dataset.to; refresh(); });
    $('playBtn').addEventListener('click', () => state.playTimer ? stopPlay() : startPlay());
    let t; $('search').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { state.q = e.target.value; refresh(); }, 150); });
    $('region').addEventListener('change', e => { state.region = e.target.value; refresh(); });
    $('minConcerts').addEventListener('change', e => { state.minConcerts = +e.target.value; refresh(); });
    $('resetBtn').addEventListener('click', () => {
      stopPlay(); Object.assign(state, {from: MIN_YEAR, to: MAX_YEAR, q: '', region: '', minConcerts: 1});
      state.genres = new Set(GENRES.map(g => g.key));
      $('search').value = ''; $('region').value = ''; $('minConcerts').value = '1';
      for (const b of document.querySelectorAll('#genreToggles button')) b.setAttribute('aria-pressed', 'true');
      refresh();
    });
    for (const b of document.querySelectorAll('.list-tabs button')) b.addEventListener('click', () => {
      document.querySelectorAll('.list-tabs button').forEach(x => x.classList.toggle('active', x === b));
      state.geo = b.dataset.geo; refresh();
    });
    $('moreBtn').addEventListener('click', () => { state.shown += PAGE; refresh(true); });
    $('drawerClose').addEventListener('click', () => { $('drawer').hidden = true; });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') $('drawer').hidden = true; });
  }

  // Play steps through the documented years one at a time.
  function startPlay() {
    const years = state.years; if (!years.length) return;
    let i = 0; $('playBtn').textContent = '■ Stop';
    const step = () => { state.from = state.to = years[i]; refresh(); i = (i + 1) % years.length; };
    step(); state.playTimer = setInterval(step, 1600);
  }
  function stopPlay() {
    if (!state.playTimer) return;
    clearInterval(state.playTimer); state.playTimer = null; $('playBtn').textContent = '▶ Play';
  }

  // Ctrl/Cmd + wheel (and trackpad pinch, which browsers report as ctrl+wheel) zooms the map;
  // a plain wheel keeps scrolling the page and shows a short hint.
  function bindCtrlWheelZoom() {
    const box = state.map.getContainer(), hint = el('div', 'zoom-hint', 'Hold Ctrl and scroll to zoom the map');
    hint.hidden = true; box.append(hint);
    let hideT, busy = false;
    box.addEventListener('wheel', e => {
      if (!(e.ctrlKey || e.metaKey)) {
        hint.hidden = false; clearTimeout(hideT); hideT = setTimeout(() => { hint.hidden = true; }, 1200);
        return;
      }
      e.preventDefault(); hint.hidden = true;
      if (busy) return; busy = true; setTimeout(() => { busy = false; }, 60);
      const step = Math.max(-1, Math.min(1, -e.deltaY / (e.deltaMode === 1 ? 3 : 100)));
      const z = Math.max(state.map.getMinZoom(), Math.min(state.map.getMaxZoom(), state.map.getZoom() + step));
      state.map.setZoomAround(state.map.mouseEventToContainerPoint(e), z);
    }, {passive: false});
  }

  function initMap() {
    if (typeof L === 'undefined') { $('map').textContent = 'Map library unavailable: the concert list below is still complete.'; return; }
    state.map = L.map('map', {scrollWheelZoom: false, touchZoom: true, zoomSnap: 0.25, minZoom: 4, maxZoom: 16, zoomControl: false}).setView([42.2, 12.6], 6);
    L.control.zoom({position: 'bottomright'}).addTo(state.map);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(state.map);
    state.layer = L.layerGroup().addTo(state.map);
    state.map.on('click', () => { $('drawer').hidden = true; });
    bindCtrlWheelZoom();
  }

  async function start() {
    const fb = $('feedbackLink'); if (CFG.feedbackUrl) fb.href = CFG.feedbackUrl; else fb.hidden = true;
    initMap(); bindControls();
    try {
      const base = CFG.dataPath || 'data/';
      const [doc, manifest] = await Promise.all([
        fetch(base + 'concerts.json').then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }),
        fetch(base + 'manifest.json').then(r => r.ok ? r.json() : null).catch(() => null)
      ]);
      if (doc.schema !== 1 || !Array.isArray(doc.concerts)) throw new Error('Unsupported dataset format');
      for (const c of doc.concerts) {
        for (const p of c.performances) p._g = genreKey(p.genre_primary) || 'noise';
        c._hay = norm([c.venue, c.city, c.province, c.region, ...c.performances.map(p => p.artist)].join(' '));
      }
      state.concerts = doc.concerts;
      state.years = [...new Set(doc.concerts.map(c => c.year))].sort();
      const regions = [...new Set(doc.concerts.map(c => c.region).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'it'));
      for (const r of regions) { const o = el('option', '', r); o.value = r; $('region').append(o); }
      if (state.years.length) $('coverageNote').textContent =
        `Currently documented: ${state.years[0]}–${state.years.at(-1)}. Earlier years are being added, back to 1976.`;
      const v = manifest && manifest.version ? `Dataset v${manifest.version} · ${(manifest.generated_at_utc || '').slice(0, 10)}` : '';
      $('version').textContent = v;
      buildGenreToggles(); refresh();
    } catch (err) {
      console.error(err);
      $('listStatus').textContent = 'The archive could not be loaded. Please try again later.';
    }
  }
  start();
})();
