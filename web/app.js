'use strict';

const byId = id => document.getElementById(id);
const number = new Intl.NumberFormat('en-US', {maximumFractionDigits: 1});
const calendar = new Intl.DateTimeFormat('en-GB', {day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'});
const months = new Intl.DateTimeFormat('en-GB', {month: 'long', year: 'numeric', timeZone: 'UTC'});
const weekday = new Intl.DateTimeFormat('en-GB', {weekday: 'long', timeZone: 'UTC'});
const places = {'City Hotel': 'Lisbon', 'Resort Hotel': 'Algarve'};
const examples = {
  'city-week': {file: 'city-week.csv', hotel: 'City Hotel'},
  'resort-week': {file: 'resort-week.csv', hotel: 'Resort Hotel'},
  summer: {file: 'evaluation-2017.csv', hotel: 'City Hotel'}
};
const state = {hotel: 'City Hotel', batches: [], reports: [], report: null, rows: [], view: [], month: '',
  day: null, peakIndex: 0, revealed: false, busy: false};
let routeVersion = 0;
let rowsCache = {id: '', rows: []};

function dateLabel(date) { return calendar.format(new Date(date + 'T12:00:00Z')); }
function value(n) { return Number.isFinite(n) ? number.format(n) : '—'; }
function hotelLabel(hotel) { return hotel + ' · ' + places[hotel]; }
function range(days) {
  const first = dateLabel(days[0].arrival_date);
  return days.length === 1 ? first : first + ' – ' + dateLabel(days.at(-1).arrival_date);
}

function notice(text = '', error = false) {
  const el = byId('status');
  el.textContent = text;
  el.classList.toggle('error', error);
  el.hidden = !text;
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  if(response.status===401 && response.headers.get('X-Hotel-Login')==='/login') {
    location.assign('/login?next='+encodeURIComponent(location.pathname+location.hash));
    throw new Error('Sign in to continue.');
  }
  if (!response.ok) {
    let reason = '';
    if (response.headers.get('content-type')?.includes('application/json')) {
      const data = await response.json();
      reason = String(data.error || data.message || '');
    }
    const fallback = response.status === 401 ? 'Sign in to access this workspace.' : 'The request failed. Please try again.';
    throw new Error(reason || fallback);
  }
  return response;
}

async function getJSON(path, options) {
  return (await api(path, options)).json();
}

function jsonRequest(method, body) {
  return {method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)};
}

function refreshControls() {
  for (const el of document.querySelectorAll('[data-example], #hotel, #file, #batch, #overview-hotel, #month')) el.disabled = state.busy;
  for (const id of ['overview-reveal','day-reveal']) byId(id).disabled = state.busy || byId(id).dataset.available !== 'true';
  byId('run').disabled = state.busy || !byId('batch').value;
  byId('upload').disabled = state.busy || !byId('file').files.length;
}
async function task(work) {
  if (state.busy) return;
  state.busy = true;
  const version = routeVersion;
  refreshControls();
  notice('Preparing your workspace…');
  try { await work(version); }
  catch (err) { if (version === routeVersion) notice(err.message || 'Unable to open this briefing.', true); }
  finally { state.busy = false; refreshControls(); }
}
async function loadBatches(selected = '') {
  state.batches = (await getJSON('/api/datasets')).datasets;
  const select = byId('batch');
  select.replaceChildren(new Option(state.batches.length ? 'Select a saved batch' : 'No saved batches yet', ''));
  for (const item of state.batches) select.add(new Option(item.name + ' · ' + value(item.rows) + ' bookings', item.id));
  select.value = selected;
}
async function loadHistory() { state.reports = (await getJSON('/api/analysis/reports')).reports.filter(r => r.type !== 'business'); }
async function rowsFor(id) {
  if (id !== rowsCache.id) {
    const data = await getJSON('/api/datasets/' + encodeURIComponent(id));
    rowsCache = {id, rows: data.rows};
  }
  return rowsCache.rows;
}
async function upload(file, filename) {
  const body = new FormData();
  body.append('file', file, filename);
  const batch = await getJSON('/api/datasets', {method: 'POST', body});
  await loadBatches(batch.id);
  return batch.id;
}
async function exampleBatch(file) {
  const batch = await getJSON('/api/datasets/examples/' + encodeURIComponent(file), {method: 'POST'});
  await loadBatches(batch.id);
  return batch.id;
}
function reportUrl(id, date = '', month = '') {
  return '#/reports/' + id + (date ? '/days/' + date : '') + (month ? '?month=' + month : '');
}
function navigate(hash, replace = false, focus = true) {
  if (hash !== location.hash) history[replace ? 'replaceState' : 'pushState'](null, '', hash);
  return route(focus);
}
function showView(name, focus) {
  for (const id of ['home', 'overview', 'day', 'history']) byId(id + '-view').hidden = id !== name;
  for (const a of document.querySelectorAll('.masthead nav a')) {
    const current = name === 'history' ? a.hash === '#/history' : name === 'home' && a.hash === '#/';
    if (current) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  }
  const heading = byId(name + '-view').querySelector('h1');
  document.title = heading.textContent.trim() + ' · Arrival Desk';
  if (focus) {
    heading.tabIndex = -1;
    heading.focus({preventScroll: true});
    window.scrollTo(0, 0);
  }
}
function renderHistory() {
  const list = byId('history-list');
  list.replaceChildren();
  if (!state.reports.length) {
    const info = document.createElement('p');
    info.textContent = 'No saved briefings yet. Open an example or upload bookings to create one.';
    list.append(info);
  }
  for (const r of state.reports) {
    const link = document.createElement('a');
    link.className = 'history-entry';
    link.href = reportUrl(r.id);
    const title = document.createElement('strong');
    title.textContent = hotelLabel(r.hotel);
    const details = document.createElement('small');
    const batch = state.batches.find(b => b.id === r.dataset_id);
    const stamp = r.created_at ? ' · ' + new Date(r.created_at).toLocaleString('en-GB', {dateStyle:'medium',timeStyle:'short'}) : '';
    details.textContent = (batch?.name || 'Booking batch') + stamp;
    link.append(title, details);
    list.append(link);
  }
}
async function openBatch(id, requestedHotel, version, month = '') {
  const rows = await rowsFor(id);
  const hotels = new Set(rows.map(r => r.hotel));
  const hotel = hotels.has(requestedHotel) ? requestedHotel : rows[0]?.hotel;
  if (!hotel) throw new Error('This batch contains no eligible bookings.');
  if (version !== routeVersion) return;
  if (hotel !== state.hotel) {
    await getJSON('/api/profile', jsonRequest('PUT', {hotel}));
    state.hotel = hotel;
    byId('hotel').value = hotel;
  }
  let saved = state.reports.find(r => r.dataset_id === id && r.hotel === hotel);
  if (!saved) {
    saved = await getJSON('/api/analysis/reports', jsonRequest('POST', {dataset_id:id, hotel}));
    state.reports.unshift(saved);
  }
  if (version === routeVersion) await navigate(reportUrl(saved.id, '', month));
}
async function route(focus = true) {
  const version = ++routeVersion;
  notice();
  const [path, query] = location.hash.slice(1).split('?');
  if (path === '/history' || path === 'history') {
    try {
      await loadHistory();
      if (version !== routeVersion) return;
      renderHistory();
      showView('history', focus);
    } catch (err) {
      if (version === routeVersion) { showView('home', focus); notice(err.message, true); }
    }
    return;
  }
  const match = /^\/reports\/([a-f0-9]{32})(?:\/days\/(\d{4}-\d{2}-\d{2}))?$/.exec(path || '');
  if (!match) {
    if (location.hash !== '#/') history.replaceState(null, '', '#/');
    showView('home', focus);
    return;
  }
  try {
    const [,id,date] = match;
    if (state.report?.id !== id) {
      notice('Opening briefing…');
      const report = await getJSON('/api/analysis/reports/' + id);
      // A saved briefing retains its daily forecasts even if the separate dataset service is offline.
      const rows = await rowsFor(report.dataset_id).catch(() => null);
      if (version !== routeVersion) return;
      state.report = {...report, days:report.days.slice().sort((a,b) => a.arrival_date.localeCompare(b.arrival_date))};
      state.rows = rows;
      state.revealed = false;
    }
    const all = state.report.days;
    const keys = [...new Set(all.map(d => d.arrival_date.slice(0,7)))];
    const requested = new URLSearchParams(query).get('month');
    state.month = keys.includes(requested) ? requested : '';
    const chosen = date && all.find(d => d.arrival_date === date);
    if (chosen && state.month && !date.startsWith(state.month)) state.month = date.slice(0,7);
    state.view = all.filter(d => d.arrival_date.startsWith(state.month));
    state.peakIndex = state.view.reduce((best, day, i, days) => day.expected > days[best].expected ? i : best, 0);
    const canonical = reportUrl(id, chosen ? date : '', state.month);
    if (location.hash !== canonical) history.replaceState(null, '', canonical);
    state.day = chosen || null;
    notice();
    if (chosen) { renderDay(); showView('day', focus); }
    else { renderOverview(keys); showView('overview', focus); drawChart(); }
  } catch (err) {
    if (version === routeVersion) {
      history.replaceState(null, '', '#/');
      showView('home', focus);
      notice(err.message || 'This briefing could not be opened.', true);
    }
  }
}
function revealButton(id, available) {
  const button = byId(id);
  button.dataset.available = String(Boolean(available));
  button.disabled = state.busy || !available;
  button.textContent = available ? (state.revealed ? 'Hide actuals' : 'Reveal actuals') : 'Actuals unavailable';
  button.setAttribute('aria-pressed', String(Boolean(available && state.revealed)));
}
function renderOverview(keys) {
  const report = state.report;
  const days = state.view;
  const peak = days[state.peakIndex];
  byId('overview-title').textContent = places[report.hotel] + ' arrival outlook';
  const batch = state.batches.find(b => b.id === report.dataset_id);
  byId('overview-scope').textContent = report.hotel + ' · ' + range(days) + ' · ' + (batch?.name || 'Saved batch');
  const hotels = new Set(state.rows ? state.rows.map(row => row.hotel) : [report.hotel]);
  for (const option of byId('overview-hotel').options) option.disabled = !hotels.has(option.value);
  byId('overview-hotel').value = report.hotel;
  const month = byId('month');
  month.replaceChildren(new Option('All months',''));
  for (const key of keys) month.add(new Option(months.format(new Date(key + '-01T12:00:00Z')), key));
  month.value = state.month;
  byId('month-control').hidden = keys.length < 2;
  byId('period-bookings').textContent = value(days.reduce((sum,d) => sum+d.bookings,0));
  byId('period-expected').textContent = value(days.reduce((sum,d) => sum+d.expected,0));
  byId('period-peak').textContent = value(peak.expected);
  byId('period-peak-date').textContent = dateLabel(peak.arrival_date);
  byId('open-peak').href = reportUrl(report.id, peak.arrival_date, state.month);
  byId('chart-scope').textContent = days.length + (days.length === 1 ? ' arrival date' : ' arrival dates') + ' · one unit is one booking';
  const known = days.filter(d => Number.isFinite(d.actual));
  const dates = new Set(days.map(day => day.arrival_date));
  const hasOutcomes = known.length > 0 || state.rows?.some(row => row.hotel === report.hotel
    && dates.has(row.arrival_date) && Number.isFinite(row.actual_arrival));
  revealButton('overview-reveal', hasOutcomes);
  byId('actual-key').hidden = !state.revealed || !known.length;
  byId('chart').setAttribute('aria-label', 'Arrival forecast and historical baseline by date. Exact values and links to each day are in the arrivals table.');
  byId('accuracy').hidden = !state.revealed || !known.length;
  if (!byId('accuracy').hidden) {
    const mae = key => (known.reduce((sum,d) => sum+Math.abs(d[key]-d.actual),0)/known.length).toFixed(2);
    byId('model-error').textContent = mae('expected');
    byId('baseline-error').textContent = mae('baseline');
    byId('error-scope').textContent = 'Mean absolute error in bookings per day · ' + known.length + ' of ' + days.length + ' dates have known results. Lower is better.';
  }
  const fragment = document.createDocumentFragment();
  for (const d of days) {
    const tr = document.createElement('tr');
    const label = tr.insertCell();
    const link = document.createElement('a');
    link.href = reportUrl(report.id, d.arrival_date, state.month);
    link.textContent = dateLabel(d.arrival_date);
    label.append(link);
    for (const n of [d.bookings,d.expected,d.baseline,state.revealed ? d.actual : null]) tr.insertCell().textContent = value(n);
    fragment.append(tr);
  }
  byId('figures-body').replaceChildren(fragment);
  renderBookingMix(byId('dimension-panel'), {rows:state.rows,hotel:report.hotel,days, revealed:state.revealed});
}
function dateLink(id, date) {
  const a = byId(id);
  if (date) { a.href = reportUrl(state.report.id,date,state.month); a.removeAttribute('aria-disabled'); }
  else { a.removeAttribute('href'); a.setAttribute('aria-disabled','true'); }
}
function renderDay() {
  const report = state.report;
  const d = state.day;
  const i = state.view.indexOf(d);
  byId('day-title').textContent = dateLabel(d.arrival_date);
  byId('day-scope').textContent = weekday.format(new Date(d.arrival_date+'T12:00:00Z')) + ' · ' + hotelLabel(report.hotel);
  byId('back-overview').href = reportUrl(report.id, '', state.month);
  dateLink('prev',state.view[i-1]?.arrival_date);
  dateLink('next',state.view[i+1]?.arrival_date);
  for (const key of ['expected','bookings','baseline']) byId(key).textContent = value(d[key]);
  const known = Number.isFinite(d.actual);
  byId('actual').textContent = state.revealed && known ? value(d.actual) : '—';
  revealButton('day-reveal',known);
  byId('compare').textContent = !known ? 'This date has no complete set of actual arrivals.' : !state.revealed
    ? 'Reveal the recorded outcome to check this forecast.'
    : 'The forecast missed by ' + Math.abs(d.expected-d.actual).toFixed(2) + ' bookings. The historical baseline missed by ' + Math.abs(d.baseline-d.actual).toFixed(2) + '.';
  byId('brief').textContent = 'Prepare for about ' + value(Math.round(d.expected)) + ' arriving reservations. Keep all ' + value(d.bookings) + ' active bookings on the arrivals list.';
  const peak = state.view[state.peakIndex];
  const peakNote = state.view.length === 1 ? '' : (d.arrival_date === peak.arrival_date ? 'This is a peak forecast date in the selected period. ' : 'The peak forecast in this period is ' + value(peak.expected) + ' bookings on ' + dateLabel(peak.arrival_date) + '. ');
  byId('summary').textContent = peakNote + 'Allow separately for walk-ins and bookings made on arrival day. Guest headcounts are unavailable.';
}

function drawChart() {
  if (!state.report || !state.view.length || byId('overview-view').hidden) return;
  const canvas = byId('chart');
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (width < 1 || height < 1) return;
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.scale(scale, scale);
  const days = state.view;
  const styles = getComputedStyle(canvas);
  const paint = name => styles.getPropertyValue(name).trim();
  const series = [['baseline',paint('--plot-baseline'),[5,4]],['expected',paint('--plot-forecast'),[]]];
  if (state.revealed) series.push(['actual',paint('--plot-actual'),[]]);
  const top = 14, left = 38, right = width - 12, bottom = height - 28;
  const max = days.reduce((prior, day) => Math.max(prior, ...series.map(s => day[s[0]] || 0)), 1);
  const power = 10 ** Math.floor(Math.log10(max / 4));
  const step = Math.max(1, ([1, 2, 5, 10].find(n => n * power >= max / 4) || 10) * power);
  const ceil = Math.ceil(max / step) * step;
  // Calendar time remains proportional when a batch has gaps between arrival dates.
  const times = days.map(d => Date.parse(d.arrival_date + 'T00:00:00Z'));
  const span = times[times.length - 1] - times[0];
  const x = i => span ? left + (right-left) * (times[i]-times[0]) / span : (left+right)/2;
  const y = v => bottom - (bottom-top) * v / ceil;
  ctx.font = '11px "Desk Sans", "Segoe UI", sans-serif';
  ctx.fillStyle = paint('--muted');
  ctx.textAlign = 'right';
  for (let v = 0; v <= ceil; v += step) {
    ctx.fillText(value(v), left - 6, y(v) + 4);
    ctx.strokeStyle = paint('--plot-grid');
    ctx.beginPath(); ctx.moveTo(left, y(v)); ctx.lineTo(right, y(v)); ctx.stroke();
  }
  ctx.strokeStyle = paint('--plot-guide');
  ctx.setLineDash([2, 4]);
  ctx.beginPath(); ctx.moveTo(x(state.peakIndex), top); ctx.lineTo(x(state.peakIndex), bottom); ctx.stroke();
  for (const [key, color, dash] of series) {
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = 2;
    ctx.setLineDash(dash);
    ctx.beginPath();
    let connected = false;
    for (const [i, d] of days.entries()) {
      if (!Number.isFinite(d[key])) { connected = false; continue; }
      if (connected) ctx.lineTo(x(i), y(d[key]));
      else ctx.moveTo(x(i), y(d[key]));
      connected = true;
    }
    ctx.stroke();
    ctx.setLineDash([]);
    for (const [i, d] of days.entries()) {
      if (!Number.isFinite(d[key]) || (days.length > 40 && i !== state.peakIndex)) continue;
      ctx.beginPath(); ctx.arc(x(i), y(d[key]), i === state.peakIndex ? 4 : 2.1, 0, Math.PI * 2); ctx.fill();
    }
  }
  ctx.fillStyle = paint('--muted');
  const compact = new Intl.DateTimeFormat('en-GB', {month: 'short', day: 'numeric', timeZone: 'UTC'});
  let lastLabel = -Infinity;
  days.forEach((day, i) => {
    const end = i === days.length - 1;
    if (!end && i !== 0 && (x(i) - lastLabel < 65 || right - x(i) < 65)) return;
    ctx.textAlign = i === 0 ? 'left' : end ? 'right' : 'center';
    ctx.fillText(compact.format(times[i]), x(i), height - 6);
    lastLabel = x(i);
  });
}

for (const button of document.querySelectorAll('[data-example]')) {
  button.addEventListener('click', () => task(async version => {
    const example = examples[button.dataset.example];
    const id = await exampleBatch(example.file);
    await openBatch(id, example.hotel, version);
  }));
}
byId('file').addEventListener('change', () => {
  byId('file-name').textContent = byId('file').files[0]?.name || 'Choose CSV file';
  refreshControls();
});
byId('hotel').addEventListener('change', () => task(async version => {
  const hotel = byId('hotel').value;
  try { await getJSON('/api/profile', jsonRequest('PUT',{hotel})); }
  catch (err) { byId('hotel').value = state.hotel; throw err; }
  state.hotel = hotel;
  if (version === routeVersion) notice();
}));
byId('batch').addEventListener('change', refreshControls);
byId('import').addEventListener('submit', event => {
  event.preventDefault();
  const file = byId('file').files[0];
  if (file) task(async version => {
    const hotel = byId('hotel').value;
    const id = await upload(file, file.name);
    byId('file').value = '';
    byId('file-name').textContent = 'Choose CSV file';
    await openBatch(id, hotel, version);
  });
});
byId('settings').addEventListener('submit', event => {
  event.preventDefault();
  if (byId('batch').value) task(version => openBatch(byId('batch').value, byId('hotel').value, version));
});
byId('overview-hotel').addEventListener('change', () => task(async version => {
  try { await openBatch(state.report.dataset_id, byId('overview-hotel').value, version, state.month); }
  finally { byId('overview-hotel').value = state.report.hotel; }
}));
byId('month').addEventListener('change', () => navigate(reportUrl(state.report.id, '', byId('month').value), true, false));
for (const id of ['overview-reveal','day-reveal']) {
  byId(id).addEventListener('click', () => { state.revealed = !state.revealed; route(false); });
}
byId('print').addEventListener('click', () => window.print());
new ResizeObserver(drawChart).observe(byId('chart'));
document.fonts.ready.then(drawChart);
window.addEventListener('hashchange', () => route());
task(async () => {
  const [profile, batches, reports] = await Promise.allSettled([getJSON('/api/profile'), loadBatches(), loadHistory()]);
  if (profile.status === 'fulfilled') state.hotel = profile.value.hotel;
  byId('hotel').value = state.hotel;
  await route(false);
  if (!byId('home-view').hidden && [profile,batches,reports].some(result => result.status === 'rejected')) {
    notice('Some workspace data could not be loaded. Refresh to retry.', true);
  }
});
