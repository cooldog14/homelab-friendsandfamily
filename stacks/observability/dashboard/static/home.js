'use strict';

(() => {
  const OPS_FRAGMENTS = new Set([
    'alerts', 'telemetry', 'services', 'media', 'pipeline',
    'backups', 'network', 'logs', 'config',
  ]);
  const REQUEST_TIMEOUT_MS = 5000;

  const fragment = location.hash.slice(1);
  if (OPS_FRAGMENTS.has(fragment)) {
    location.replace('/ops#' + fragment);
    return;
  }

  const servicesBody = document.getElementById('services-body');
  const weatherBody = document.getElementById('weather-body');
  const headlineList = document.getElementById('headline-list');
  const searchInput = document.getElementById('home-search');
  let groupViews = [];
  let emptyState = null;

  async function fetchJson(path) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    try {
      const response = await fetch(path, {
        signal: controller.signal,
        cache: 'no-store',
        headers: { Accept: 'application/json' },
      });
      if (!response.ok) throw new Error('HTTP ' + response.status);
      return await response.json();
    } finally {
      clearTimeout(timer);
    }
  }

  function hostnameOf(url) {
    try {
      return new URL(url).hostname.toLowerCase();
    } catch (err) {
      return '';
    }
  }

  function showEmpty(message) {
    servicesBody.replaceChildren();
    groupViews = [];
    const note = document.createElement('p');
    note.className = 'empty';
    note.textContent = message;
    servicesBody.appendChild(note);
  }

  function buildServices(groups) {
    servicesBody.replaceChildren();
    groupViews = [];
    const fragment = document.createDocumentFragment();
    for (const group of groups) {
      if (!group || typeof group.label !== 'string' || !Array.isArray(group.links)) continue;
      const links = group.links.filter(
        (link) => link && typeof link.label === 'string' && typeof link.url === 'string'
      );
      if (!links.length) continue;
      const section = document.createElement('div');
      section.className = 'home-group' + (group.label === 'Favorites' ? ' home-favorite' : '');
      const head = document.createElement('div');
      head.className = 'home-group-head';
      const title = document.createElement('h3');
      title.textContent = group.label;
      head.appendChild(title);
      section.appendChild(head);
      const grid = document.createElement('div');
      grid.className = 'home-links';
      const items = [];
      for (const link of links) {
        const anchor = document.createElement('a');
        anchor.className = 'home-link';
        anchor.href = link.url;
        anchor.textContent = link.label;
        const haystack = (link.label + ' ' + hostnameOf(link.url)).toLowerCase();
        items.push({ el: anchor, haystack });
        grid.appendChild(anchor);
      }
      section.appendChild(grid);
      fragment.appendChild(section);
      groupViews.push({ el: section, items });
    }
    emptyState = document.createElement('p');
    emptyState.className = 'empty hidden';
    emptyState.textContent = 'No matching services';
    fragment.appendChild(emptyState);
    servicesBody.appendChild(fragment);
  }

  function applyFilter() {
    if (!groupViews.length) return;
    const query = searchInput.value.trim().toLowerCase();
    let visible = 0;
    for (const group of groupViews) {
      let groupVisible = 0;
      for (const item of group.items) {
        const match = !query || item.haystack.includes(query);
        item.el.classList.toggle('hidden', !match);
        if (match) groupVisible += 1;
      }
      group.el.classList.toggle('hidden', groupVisible === 0);
      visible += groupVisible;
    }
    if (emptyState) {
      emptyState.textContent = query ? 'No matching services' : '';
      emptyState.classList.toggle('hidden', !(query && visible === 0));
    }
  }

  function firstVisibleLink() {
    for (const group of groupViews) {
      if (group.el.classList.contains('hidden')) continue;
      for (const item of group.items) {
        if (!item.el.classList.contains('hidden')) return item.el;
      }
    }
    return null;
  }

  function wireSearch() {
    searchInput.addEventListener('input', applyFilter);
    searchInput.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        searchInput.value = '';
        applyFilter();
      } else if (event.key === 'Enter') {
        const first = firstVisibleLink();
        if (first) {
          event.preventDefault();
          location.assign(first.href);
        }
      }
    });
    document.addEventListener('keydown', (event) => {
      if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target;
      const tag = target && target.tagName ? target.tagName : '';
      if (target && target.isContentEditable) return;
      if (/^(INPUT|TEXTAREA|SELECT)$/.test(tag)) return;
      event.preventDefault();
      searchInput.focus();
      searchInput.select();
    });
  }

  async function loadWeather() {
    let weather = null;
    try {
      const data = await fetchJson('/api/home/weather');
      weather = data ? data.weather : null;
    } catch (err) {
      weather = null;
    }
    const fields = weather
      ? [weather.current_c, weather.high_c, weather.low_c, weather.rain_pct]
      : [];
    if (fields.length === 4 && fields.every((v) => typeof v === 'number' && Number.isFinite(v))) {
      weatherBody.textContent =
        weather.current_c + ' °C now · ' +
        weather.low_c + '–' + weather.high_c + ' °C today · ' +
        weather.rain_pct + '% rain';
    } else {
      weatherBody.textContent = 'Forecast unavailable';
    }
  }

  async function loadHeadlines() {
    let headlines = null;
    try {
      const data = await fetchJson('/api/home/headlines');
      headlines = data ? data.headlines : null;
    } catch (err) {
      headlines = null;
    }
    headlineList.replaceChildren();
    if (!Array.isArray(headlines)) return;
    for (const item of headlines.slice(0, 3)) {
      if (!item || typeof item.title !== 'string' || typeof item.url !== 'string') continue;
      let safe = false;
      try {
        const parsed = new URL(item.url);
        safe = parsed.protocol === 'http:' || parsed.protocol === 'https:';
      } catch (err) {
        safe = false;
      }
      if (!safe) continue;
      const row = document.createElement('li');
      const anchor = document.createElement('a');
      anchor.href = item.url;
      anchor.textContent = item.title;
      row.appendChild(anchor);
      headlineList.appendChild(row);
    }
  }

  async function loadServices() {
    try {
      const data = await fetchJson('/api/home/services');
      if (!data || !Array.isArray(data.groups)) throw new Error('invalid response');
      if (data.groups.length === 0) {
        showEmpty('No service links configured');
        return;
      }
      buildServices(data.groups);
      if (!groupViews.length) {
        showEmpty('No service links configured');
        return;
      }
      applyFilter();
    } catch (err) {
      showEmpty('Service links unavailable');
    }
  }

  wireSearch();
  loadServices();
  loadWeather();
  loadHeadlines();
})();
