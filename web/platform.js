'use strict';

const el = id => document.getElementById(id);
const pages = {
  overview: ['Overview', 'house'],
  planning: ['Staff planning', 'calendar-days'],
  analytics: ['Analytics', 'chart-no-axes-combined'],
  assistant: ['AI Assistant', 'sparkles'],
  reports: ['Reports & Data', 'files']
};
const samples = [
  ['operations-summer.csv', 'Summer operations', 'Hotel performance, channels and booking outcomes.', 'Historical bookings', null],
  ['city-week.csv', 'A week in Lisbon', 'Forecast arrivals at the city hotel.', 'Arrival snapshot', 'City Hotel'],
  ['resort-week.csv', 'The Algarve resort', 'Explore a week at the resort front desk.', 'Arrival snapshot', 'Resort Hotel'],
  ['evaluation-2017.csv', 'Summer forecast replay', 'Review the seasonal holdout and compare actuals.', 'Arrival snapshot', null],
  ['classroom-example.csv', 'Corporate bookings', '16 bookings across two hotels, 4–6 June 2017.', 'Historical bookings', '']
];
const classroomExample = samples.findIndex(([file]) => file === 'classroom-example.csv');
const downloadExample = '<a class="button soft" href="/classroom-example.csv" download="classroom-example.csv">Download example CSV</a>';
const prompts = ['Summarise booking performance.', 'Compare booking volume by lead time.', 'Which date has the highest expected arrivals?', 'Prepare a front desk shift handover.'];
const state = {
  batches: [], reports: [], dataset: '', profile: '', filters: {}, data: null,
  saved: null, answer: null, chat: [], question: '', askError: '', error: '', upload: null, busy: '', ready: false
};
let page = 'home', reportId = '', readVersion = 0, routeVersion = 0, noticeTimer, observer;
const charts = [];
let dayDetail=null;
let planSelection = '', planFull = false, planScope = '', planResult = null;
const nf = new Intl.NumberFormat('en-GB', {maximumFractionDigits:1});
const dates = new Intl.DateTimeFormat('en-GB', {day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num = n => Number.isFinite(n) ? nf.format(n) : '—';
const pct = n => Number.isFinite(n) ? num(100*n)+'%' : '—';
const currency=new Intl.NumberFormat('en-IE',{style:'currency',currency:'EUR',minimumFractionDigits:2,maximumFractionDigits:2});
const eur = n => Number.isFinite(n) ? currency.format(n) : '—';
const date = s => s && !Number.isNaN(Date.parse(s)) ? dates.format(new Date(s)) : '—';
const shortDate = s => s ? date(s).replace(/\s+\d{4}$/, '') : '—';
const icon = (name,size=18) => `<svg class="icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><use href="/icons.svg#${name}"></use></svg>`;
const emblem = `<svg class="emblem" width="41" height="44" viewBox="0 0 44 48" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true"><path d="M2 42h40M4 39h36M7 39V19l9-3v23m0-28 6-6 6 6v28m0-23 9 3v20M19 39V28a3 3 0 0 1 6 0v11M19 13h6m-6 4h6m-6 4h6m-15 0v3m3-4v3m-3 4v3m3-4v3m18-9v3m3-2v3m-3 2v3m3-2v3M22 5V2"/></svg>`;
const brand = `<a class="brand" href="#/" aria-label="Hotel Intelligence Platform home">${emblem}<span>Hotel Intelligence<small>PLATFORM</small></span></a>`;
const scopeName = () => state.filters.hotel || 'All properties';
const batch = () => state.batches.find(b=>b.id===state.dataset);
const option = (v,label,chosen) => `<option value="${escapeHtml(v)}"${chosen===v?' selected':''}>${escapeHtml(label)}</option>`;
const link = (href,txt,kind='',ico='arrow-right') => `<a class="button ${kind}" href="${escapeHtml(href)}">${escapeHtml(txt)} ${icon(ico,16)}</a>`;
const button = (action,txt,kind='',ico='') => `<button type="button" class="button ${kind}" data-action="${action}">${ico?icon(ico,16):''}${escapeHtml(txt)}</button>`;
const period = list => list?.length ? [...new Set(list.map(x=>x.arrival_date))].sort() : [];
function storeGet(key) { try { return localStorage.getItem('hip:'+key); } catch { return null; } }
function storeSet(key,value) { try { localStorage.setItem('hip:'+key,value); } catch {} }
function status(message) {
  clearTimeout(noticeTimer);
  el('toast').textContent = message;
  el('toast').hidden = !message;
  if(message) noticeTimer = setTimeout(()=>{ el('toast').hidden = true; },5500);
}
async function request(url,options={}) {
  const response=await fetch(url,options);
  if(url==='/api/profile' && response.ok) state.sessionLogin=response.headers.get('X-Hotel-Session')==='1';
  if(response.status===401 && response.headers.get('X-Hotel-Login')==='/login') {
    const target=location.pathname+(page==='home'?'#/overview':location.hash);
    location.assign('/login?next='+encodeURIComponent(target));
    throw new Error('Sign in to continue.');
  }
  if(!response.ok) {
    const payload=await response.json().catch(()=>({}));
    const fallback=response.status===413?'This file is too large. Choose a CSV under 5 MB.':`Request failed (${response.status}). Try again.`;
    throw Object.assign(new Error(payload.error || fallback),{code:payload.code,status:response.status});
  }
  return response;
}
const json = async (url,options) => (await request(url,options)).json();
const body = (data,method='POST') => ({method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
const scope = () => ({dataset_id:state.dataset,filters:{...state.filters}});
async function uploadFile(file,name) {
  const form=new FormData();
  form.append('file',file,name);
  return json('/api/datasets',{method:'POST',body:form});
}
async function ensureSample(file) {
  const sample=await json('/api/datasets/examples/'+encodeURIComponent(file),{method:'POST'});
  if(!state.batches.some(b=>b.id===sample.id)) state.batches.unshift(sample);
  return sample;
}
function batchLabel(b) {
  return state.batches.some(item=>item.id!==b.id && item.name===b.name) ? b.name+' · '+b.id.slice(0,7) : b.name;
}
async function readData() {
  const version=++readVersion;
  const data=await json('/api/analysis/overview',body(scope()));
  if(version===readVersion) state.data=data;
}
function resetConversation() { state.answer=null; state.chat=[]; state.question=''; state.askError=''; }
async function switchBatch(id,hotel) {
  const available=state.batches.find(b=>b.id===id)?.options?.hotels;
  if(hotel && available?.length && !available.includes(hotel)) hotel=available[0];
  let filters=hotel?{hotel}:{};
  let data=await json('/api/analysis/overview',body({dataset_id:id,filters}));
  if(hotel && !available?.length && data.options.hotels.length && !data.options.hotels.includes(hotel)) {
    filters={hotel:data.options.hotels[0]}; data=await json('/api/analysis/overview',body({dataset_id:id,filters}));
  }
  ++readVersion;
  state.dataset=id; state.filters=filters; state.data=data; resetConversation();
  storeSet('dataset',id);
}
async function init() {
  if(state.ready) return;
  const [settings,library,reports]=await Promise.all([json('/api/profile'),json('/api/datasets'),json('/api/analysis/reports')]);
  state.batches=library.datasets; state.profile=settings.hotel; state.reports=reports.reports;
  const last=state.batches.find(b=>b.id===storeGet('dataset'));
  if(last) await switchBatch(last.id,state.profile);
  state.ready=true;
}
function announceFailure(err) {state.error=err.message || 'The operation could not be completed.';}
function loading() {return `<section class="empty"><span class="loader" aria-hidden="true"></span><h2>Opening your workspace</h2><p>Loading the selected booking batch.</p></section>`;}
function empty(title,desc) {return `<div class="empty"><span class="empty-icon">${icon('database',22)}</span><h3>${escapeHtml(title)}</h3><p>${escapeHtml(desc)}</p></div>`;}
function panel(title,meta,content,klass='') {return `<section class="panel ${klass}"><div class="panel-head"><div><h2>${escapeHtml(title)}</h2>${meta?`<p>${escapeHtml(meta)}</p>`:''}</div></div>${content}</section>`;}
function table(headers,rows) {return `<div class="scroll-table" role="region" aria-label="${escapeHtml(headers.join(', '))}" tabindex="0"><table><thead><tr>${headers.map(h=>`<th scope="col">${escapeHtml(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(c=>`<tr>${c.map(v=>`<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;}
function metric(title,number,sub,ico) {return `<div class="metric"><div class="metric-label">${icon(ico,18)}<span>${escapeHtml(title)}</span></div><strong>${escapeHtml(number)}</strong><small>${escapeHtml(sub)}</small></div>`;}
function errorBox() {return state.error?`<div class="errorbox" role="alert">${icon('triangle-alert')}<span>${escapeHtml(state.error)}</span>${button('retry','Retry','plain')}</div>`:'';}
function filterText(filters=state.filters) { return Object.entries(filters).filter(([k])=>k!=='hotel').map(([k,v])=>`${({date_from:'From',date_to:'Through',market_segment:'Segment',distribution_channel:'Channel',customer_type:'Customer'})[k]||k} ${v}`).join(' · '); }
function sourceLabel(b) {
  if(b?.example===true) return 'Official example';
  return b?.example===false?'Uploaded CSV':'Saved batch';
}
function dateRange(first,last) {
  if(!first || !last) return '';
  return first===last ? date(first) : date(first)+' – '+date(last);
}
function dataScope(change=false) {
  const b=batch();
  if(!b) return '';
  const days=state.data?.days || [];
  const observed=dateRange(days[0]?.arrival_date,days.at(-1)?.arrival_date);
  const available=dateRange(b.options?.min_date,b.options?.max_date);
  const periodLabel=observed || (state.data?'No matching arrival dates':'');
  const scope=[b.name,scopeName(),periodLabel,!observed&&available?'Batch dates '+available:'',filterText()].filter(Boolean).join(' · ');
  return `<div class="scope-caption">${icon('database',14)}<strong>${sourceLabel(b)}</strong><span>${escapeHtml(scope)}</span>${change?`<a href="#/${page}?import">Change data</a>`:''}</div>`;
}
function landing() {
  const k=state.data?.kpis, trend=PlatformCharts.trendRows(state.data?.days||[]);
  const peak=trend.reduce((max,d)=>d.expected>(max?.expected??0)?d:max,null);
  const first=trend[0]?.arrival_date, last=trend.at(-1)?.arrival_date;
  const span=dateRange(first,last);
  const feature=(key,title,desc,ico)=>`<a class="feature" href="#/${key}"><span class="feature-icon">${icon(ico,24)}</span><h3>${title}</h3><p>${desc}</p><span class="feature-arrow">${icon('arrow-up-right',19)}</span></a>`;
  return `<div class="landing"><header class="landing-nav"><div class="landing-width">${brand}<nav aria-label="Main navigation"><a href="#/" aria-current="page">Home</a><a href="#/overview">Overview</a><a href="#/analytics">Analytics</a></nav>${link('#/overview','Enter Platform','gold','arrow-up-right')}</div></header>
  <main id="main-content" tabindex="-1"><section class="land-hero"><picture><source media="(max-width:800px)" type="image/avif" srcset="/lobby-800.avif"><source type="image/avif" srcset="/lobby-1280.avif"><img src="/lobby.webp" alt="" width="1600" height="800" fetchpriority="high"></picture><div class="land-shade"></div><div class="landing-width land-inner"><div class="hero-text"><p class="overline"><i></i> HOTEL BUSINESS ANALYTICS</p><h1>Hotel Intelligence<br><em>Platform</em></h1><p class="intro">Understand your bookings, anticipate arrivals and plan the next front desk shift.</p><div class="hero-actions">${link('#/overview?import','Import booking CSV','gold','upload-cloud')}${k?link('#/overview','Open dashboard','glass'):exampleButton('glass')}</div></div>
  ${k?`<div class="land-preview"><div class="preview-label">${icon('activity',16)} ${sourceLabel(batch())} · Arrival outlook</div><p class="preview-batch">${escapeHtml(batch()?.name)}</p><div class="preview-number">${num(k.expected)}<small>expected arrivals in the period</small></div>
    ${first?`<div class="preview-period">${icon('calendar-days',14)} ${escapeHtml(span)}</div>`:''}
    <div class="preview-foot">${icon('map-pin',14)} <span>${escapeHtml(scopeName())}${peak?' · Peak day '+shortDate(peak.arrival_date):''}</span></div></div>`:''}</div></section>
  ${state.error?`<div class="landing-width">${errorBox()}</div>`:''}<section id="features" class="landing-width features"><div class="feature-intro"><p class="overline dark"><i></i> THE WORKSPACE</p><h2>Explore the platform</h2>${downloadExample}</div>
  ${feature('analytics','Analytics','Explore booking channels, customer groups and cancellation risk.','chart-no-axes-combined')}
  ${feature('assistant','AI Assistant','Ask about performance and inspect the tools behind each answer.','sparkles')}
  ${feature('reports','Reports &amp; Data','Import booking files and save reports for the next handover.','files')}</section></main>
  <footer class="land-footer landing-width">${brand}<span>Hotel operations workspace</span></footer></div>`;
}
function sidebar() {
  return `<aside class="sidebar">${brand}<nav aria-label="Workspace navigation">${Object.entries(pages).map(([key,[label,ico]])=>`<a href="#/${key}" ${page===key?'aria-current="page"':''}>${icon(ico,19)}<span>${label}</span>${page===key?'<i></i>':''}</a>`).join('')}</nav><div class="side-end"><div class="side-rule"></div><a href="/desk.html#/">${icon('book-open',17)} Arrival Desk ${icon('arrow-up-right',13)}</a><a href="#/">${icon('compass',17)} Platform home</a>${state.sessionLogin?'<form method="post" action="/logout"><button class="sign-out" type="submit">Sign out</button></form>':''}</div></aside>`;
}
function topbar() {
  const opts=state.data?.options?.hotels || [];
  return `<header class="topbar"><div class="crumb"><a href="#/" aria-label="Platform home">${icon('hotel',17)}</a>${icon('chevron-right',13)}${pages[page][0]}</div><div class="top-controls"><label class="select-wrap">${icon('hotel',15)}<span class="sr-only">Property</span><select id="property" ${!state.data?'disabled':''}>${option('','All properties',state.filters.hotel||'')}${opts.map(h=>option(h,h,state.filters.hotel)).join('')}</select></label><label class="select-wrap"><span class="sr-only">Booking batch</span>${icon('database',15)}<select id="batch-picker" ${!state.ready||!state.batches.length?'disabled':''}>${!state.dataset?option('','Choose a booking batch',''):''}${state.batches.map(b=>option(b.id,sourceLabel(b)+' · '+batchLabel(b),state.dataset)).join('')}</select></label></div></header>`;
}
const banners={
  planning:['OPERATIONS WORKSPACE','Staff planning','Compare the outlook for the same arrival day one week, three days and one day ahead.'],
  overview:['OPERATIONS WORKSPACE','Dashboard Overview','Performance, booking trends and the arrival outlook for your selected property.'],
  analytics:['BUSINESS INTELLIGENCE','Analytics','Explore booking patterns, customer segments and exposure to non-arrival risk.'],
  assistant:['ANALYSIS WORKSPACE','AI Assistant','Ask about hotel performance, forecasts and the bookings behind them.'],
  reports:['WORKSPACE LIBRARY','Reports & Data','Manage your booking datasets and saved operational briefings.']
};
function banner() {const [over,title,desc]=banners[page];return `<section class="banner"><div class="banner-picture"></div><div class="banner-content"><p class="overline"><i></i>${over}</p><h1>${title}</h1><p>${desc}</p></div></section>`;}

function filters(full=false) {
  const opt=state.data?.options||{};
  const select=(key,title,list)=>`<label>${title}<select name="${key}">${option('','All '+title.toLowerCase(),state.filters[key]||'')}${(list||[]).map(v=>option(v,v,state.filters[key])).join('')}</select></label>`;
  const range=(key,title)=>`<label>${title}<input type="date" name="${key}" value="${escapeHtml(state.filters[key]||'')}" ${opt.min_date?`min="${escapeHtml(opt.min_date)}"`:''} ${opt.max_date?`max="${escapeHtml(opt.max_date)}"`:''}></label>`;
  return `<details class="filters" ${full||filterText()?'open':''}><summary>${icon('list-filter',16)} Analysis filters <span>${escapeHtml(filterText()||'All dates & segments')}</span>${icon('chevron-down',15)}</summary><form id="filters">${range('date_from','From')}${range('date_to','Through')}${select('market_segment','Segments',opt.market_segments)}${select('distribution_channel','Channels',opt.distribution_channels)}${select('customer_type','Customer types',opt.customer_types)}<button class="button navy" type="submit">Apply filters</button>${button('reset','Reset','plain')}</form></details>`;
}
function kpis(data) {
  const k=data.kpis, cancellation=k.bookings && Number.isFinite(k.canceled)?pct(k.canceled/k.bookings):'—';
  return `<div class="metrics">${metric('Total bookings',num(k.bookings),'In selected scope','bed-double')}${metric('Cancellation rate',cancellation,Number.isFinite(k.canceled)?`${num(k.canceled)} cancelled bookings`:'Outcome breakdown unavailable','calendar-days')}${metric('Average daily rate',eur(k.adr),'Mean recorded rate · EUR','circle-dollar-sign')}${metric('Expected arrivals',num(k.expected),`${num(k.eligible)} eligible reservations`,'calendar-check')}</div>`;
}
function chartFrame(id,rawTable='',hint='') {return `<div class="plot" id="${id}" role="img" aria-label="${escapeHtml(hint)}"></div>${rawTable?`<details class="chart-values"><summary>View chart data</summary>${rawTable}</details>`:''}`;}
function groupedTable(group) {
  return table(['Group','Bookings','Non-arrival rate','ADR'],group.map(g=>[escapeHtml(g.label),num(g.bookings),pct(g.non_arrival_rate),eur(g.adr)]));
}
function groupPanel(key,title,subtitle,id,groups) {
  const rows=groups[key]||[];
  if(key==='lead_time' && rows.length && rows.every(g=>g.non_arrival_rate==null)) {
    return panel(title,subtitle,empty('Observed outcomes unavailable','This selection does not contain complete arrival outcomes.'));
  }
  const useful=rows.length && rows.some(g=>!['unknown','unavailable','not available','unspecified','(missing)'].includes(String(g.label).toLowerCase()));
  return panel(title,subtitle,useful?chartFrame(id,groupedTable(rows),title+' across selected bookings. Open chart data for exact figures.'):empty('No '+title.toLowerCase()+' data','This booking batch does not include the required fields.'));
}
function ledger(days) {
  if(!days.length) return empty('No dates in this scope','Change the dates or property to see bookings.');
  return table(['Arrival date','Property','Bookings','Eligible','Expected','Baseline','Daily desk'],days.map(d=>[
    escapeHtml(date(d.arrival_date)),escapeHtml(d.hotel),num(d.bookings),num(d.eligible),num(d.expected),num(d.baseline),
    d.eligible?`<button class="table-action" data-day="${escapeHtml(d.arrival_date)}" data-hotel="${escapeHtml(d.hotel)}">Open ${icon('arrow-up-right',13)}</button>`:'—'
  ]));
}
function overview(data) {
  const days=data.days||[], k=data.kpis;
  const span=period(days);
  const ranked=days.filter(d=>d.eligible>0).sort((a,b)=>a.arrival_date.localeCompare(b.arrival_date)||String(a.hotel).localeCompare(String(b.hotel)));
  const next=ranked[0], busy=ranked.reduce((a,b)=>b.expected>(a?.expected??-1)?b:a,null);
  const chartDays=PlatformCharts.trendRows(days);
  const trendTable=table(['Arrival date','Bookings','Expected arrivals','Baseline'],chartDays.map(d=>[date(d.arrival_date),num(d.bookings),num(d.expected),num(d.baseline)]));
  const focus=next?`<article class="forecast-card"><p class="overline"><i></i> NEXT-DAY ARRIVAL FORECAST</p><h2>${escapeHtml(date(next.arrival_date))}</h2><strong>${num(next.expected)}</strong><p>expected arrivals · ${escapeHtml(next.hotel)}</p><small>First eligible date in the selection</small><button class="button gold" type="button" data-day="${escapeHtml(next.arrival_date)}" data-hotel="${escapeHtml(next.hotel)}">Open daily briefing ${icon('arrow-right',15)}</button></article>`:'';
  return `${filters()}${kpis(data)}<div class="overview-grid">${panel('Booking & arrival trend',span.length?shortDate(span[0])+' – '+date(span.at(-1)):'Selected period',days.length?chartFrame('trend-chart',trendTable,'Daily bookings, forecast and baseline'):empty('No matching dates','Adjust the selected filters.'),'trend-panel')}
  <section class="panel insight-panel"><p class="overline dark">${icon('sparkles',17)} OPERATIONAL INSIGHT</p><h2>Front desk outlook</h2>${busy?`<p>The busiest forecast is <strong>${num(busy.expected)} arriving bookings</strong> at ${escapeHtml(busy.hotel)} on ${escapeHtml(date(busy.arrival_date))}.</p>`:'<p>No eligible reservations in this scope.</p>'}<div class="insight-rule"></div><div class="note-stat">${icon('users',18)}<span><b>${num(k.eligible)}</b> bookings active the night before arrival</span></div>${link('#/assistant','Ask the assistant','text-link','arrow-right')}</section></div>
  <div class="secondary-grid">${groupPanel('distribution_channel','Bookings by channel','Distribution of the selected bookings','channel-chart',data.groups)}${focus}</div>
  ${link('#/planning','Plan staffing 1, 3 or 7 days ahead','soft')}${panel('Daily forecast ledger','Open a date for its next-day forecast and handover under the current filters.',ledger(days))}`;
}
function analytics(data) {
  const risk=data.risk||[];
  const riskTable=risk.length?table(['Source row','Property','Arrival date','Lead time','Non-arrival risk'],risk.map(r=>[num(r.row),escapeHtml(r.hotel),escapeHtml(date(r.arrival_date)),`${num(r.lead_time)} days`,`<strong class="risk-rate">${pct(r.probability)}</strong>`])):empty('No eligible reservations','Change the scope or upload a booking batch with eligible reservations.');
  return `${filters(true)}${kpis(data)}<div class="analytics-grid">${groupPanel('lead_time','Non-arrival rate by lead time','Observed non-arrival rate by advance booking window','lead-chart',data.groups)}${groupPanel('distribution_channel','Bookings by channel','Share of bookings by distribution channel','channel-chart',data.groups)}${groupPanel('market_segment','Market segments','Booking volume by market segment','segment-chart',data.groups)}${groupPanel('customer_type','Customer groups','Booking volume by customer type','customer-chart',data.groups)}</div>
  ${panel('Highest-risk reservations','Previous-evening forecast. Source row numbers exclude the CSV header.',riskTable+link('#/planning','Compare risks 1, 3 or 7 days ahead','text-link'))}
  ${data.notes?.length?`<details class="method"><summary>${icon('circle-help',16)} About these metrics</summary>${data.notes.map(n=>`<p>${escapeHtml(n)}</p>`).join('')}</details>`:''}`;
}
function planningView(data) {
  const days = data.days || [], scopeId = JSON.stringify(scope());
  if (planScope !== scopeId) {
    planScope = scopeId; planResult = null;
    planSelection = days.length ? JSON.stringify([days[0].hotel, days[0].arrival_date]) : '';
    planFull = batch()?.example === true && batch()?.name === 'operations-summer.csv';
  }
  const sliced = ['market_segment','distribution_channel','customer_type'].some(k => state.filters[k]);
  const choices = days.map(d => option(JSON.stringify([d.hotel,d.arrival_date]), date(d.arrival_date)+' · '+d.hotel, planSelection)).join('');
  const form = days.length ? `<form id="staff-form" class="staff-controls"><label>Arrival date and hotel <select id="plan-day" aria-label="Arrival date and hotel">${choices}</select></label>
    ${sliced ? '<p>With a segment or channel filter, only bookings in that selection are forecast.</p>' : `<label><input id="plan-full" type="checkbox" ${planFull?'checked':''}> Full hotel ledger: include an allowance for bookings made later</label>`}
    <button type="submit" class="button navy">Compare forecasts</button></form>` : empty('No dates in this selection','Change the filters or choose another booking batch.');
  let result = '';
  if (planResult) {
    const plans = [...planResult.forecasts].reverse(), totals = plans.some(f => f.total_expected != null);
    const headers = ['Planning evening','Time before arrival','Active bookings','Expected from active bookings'];
    if (totals) headers.push('Expected from later bookings','Expected total arrivals');
    const rows = plans.map(f => {
      const values = [date(f.as_of), f.horizon+' '+(f.horizon===1?'day':'days'), num(f.active), num(f.booked_expected)];
      if (totals) values.push(num(f.later_expected), '<strong>'+num(f.total_expected)+'</strong>');
      return values;
    });
    const detail = plans.map(f => `<details class="chart-values"><summary>Booking risks · ${f.horizon} ${f.horizon===1?'day':'days'} ahead</summary>${f.risk.length?table(['Source row','Days booked in advance','Predicted non-arrival'], f.risk.map(r=>[num(r.row),num(r.lead),pct(r.risk)])):'No active bookings at this cutoff.'}</details>`).join('');
    const observed = planResult.history && totals ? `<details class="chart-values"><summary>Reveal actual arrivals</summary><p>${num(planResult.observed_in_ledger)} bookings arrived in the selected ledger.</p></details>` : '';
    result = panel(planResult.hotel+' · '+date(planResult.arrival_date), plans.length===1?'This snapshot records only the displayed planning evening.':'Each row uses only reservations still open at the end of that planning evening.',
      table(headers,rows)+(totals?'<p>Later bookings use historical averages for the reference hotels, by month and weekday. Figures count reservations, not people.</p>':'')+observed+detail);
  }
  const template = 'hotel,arrival_date,lead_time,previous_cancellations,as_of_date\nCity Hotel,2026-12-07,9,0,2026-12-06\nCity Hotel,2026-12-09,12,0,2026-12-06\nCity Hotel,2026-12-13,15,0,2026-12-06\n';
  return filters(true)+panel('Plan an arrival day','For a full comparison, choose a booking-history CSV such as Summer operations.',form)+result+
    `<details class="method"><summary>Using a live booking list</summary><p>Upload one evening per file. Include reservations still open that evening. The arrival date must be 1, 3 or 7 days later. Without as_of_date a snapshot covers only the previous evening. Basic snapshots use a horizon-specific logistic model; complete ledgers use boosted trees.</p><a download="staff-snapshot.csv" href="data:text/csv;charset=utf-8,${encodeURIComponent(template)}">Download snapshot example</a></details>`;
}
function resultTools(tools) {
  return tools?.length?`<section class="tool-results"><h3>${icon('layers',16)} Tool activity</h3>${tools.map(t=>{
    const count=t.result?.count;
    const source=t.source==='deepseek'?'Requested by DeepSeek and calculated on the server.':t.source==='local'?'Calculated by local analytics.':'';
    return `<details><summary>${icon('circle-check',15)}<code>${escapeHtml(t.name)}</code>${Number.isFinite(count)?`<span>${num(count)} bookings</span>`:''}${icon('chevron-down',14)}</summary>${source?`<p class="tool-source">${source}</p>`:''}<pre>${escapeHtml(JSON.stringify(t.result,null,2))}</pre></details>`;
  }).join('')}</section>`:'';
}
function answerBlock(entry,latest=false) {
  const usedTools=!!entry.tools?.length;
  const origin=entry.mode==='deepseek'?(usedTools?'DeepSeek · tool-assisted':'DeepSeek'):usedTools?'Local analysis tools':'';
  const outcome={clarify:'Clarification',no_data:'Data unavailable',unsupported:'Outside available analysis',invalid:'Request guidance'}[entry.status];
  const label=[origin,outcome].filter(Boolean).join(' · ')||'Request guidance';
  const choices=latest && entry.suggestions?.length?`<div class="follow-ups" aria-label="Suggested replies">${entry.suggestions.map(s=>`<button type="button" class="button soft" data-followup="${escapeHtml(s.question)}">${escapeHtml(s.label)} ${icon('arrow-right',13)}</button>`).join('')}</div>`:'';
  return `<article class="chat-entry"><div class="user-query">${escapeHtml(entry.question)}</div><div class="assistant-reply"><div class="reply-author"><span>${icon('sparkles',17)}</span><strong>Hotel Intelligence</strong><small>${label}${entry.mode==='deepseek' && entry.model?' · '+escapeHtml(entry.model):''}</small></div>${entry.notice?`<p class="reply-notice">${escapeHtml(entry.notice)}</p>`:''}<div class="answer-text">${escapeHtml(entry.answer)}</div>${resultTools(entry.tools)}${latest&&entry.answer_id&&usedTools&&entry.status==='ok'?button('save-answer','Save briefing','soft','save'):''}${choices}</div></article>`;
}
function assistant() {
  return `${filters()}<div class="assistant-grid"><section class="panel chat"><div class="panel-head"><div><h2>Analysis conversation</h2><p>Ask in English or Chinese. Follow-up questions use this conversation and the current filters.</p></div>${icon('messages-square',22)}</div><div class="thread" aria-live="polite">${state.chat.length?state.chat.map((x,i)=>answerBlock(x,i===state.chat.length-1)).join(''):`<div class="chat-welcome"><div class="assistant-orb">${icon('sparkles',30)}</div><h3>What would you like to explore?</h3><p>Ask how many bookings are expected to arrive on a busy date, or compare bookings by channel.</p></div>`}</div>${state.askError?`<p class="validation failed" role="alert">${escapeHtml(state.askError)}</p>`:''}<form id="ask-form"><label class="sr-only" for="question">Question for the assistant</label><textarea id="question" rows="2" maxlength="600" required aria-describedby="question-limit" placeholder="${state.chat.length?'Ask a follow-up…':'Ask about your hotel data…'}">${escapeHtml(state.question)}</textarea><button class="button gold" type="submit">${icon('send',16)} Ask</button></form><small id="question-limit">Up to 600 characters per question.</small></section>
  <aside class="assistant-side"><div class="navy-card"><div class="overline">${icon('sparkles',17)} AI INSIGHTS</div><h2>Suggested questions</h2></div><div class="suggestions">${prompts.map((p,i)=>`<button type="button" data-prompt="${i}">${escapeHtml(p)}${icon('arrow-up-right',15)}</button>`).join('')}</div><div class="assistant-scope"><h3>Analysis scope</h3>${dataScope()}<p>Open a tool result to see the figures used in the answer.</p></div></aside></div>`;
}
function reportTitle(r) {return r.assistant||r.answer_id?'Assistant briefing':r.type==='business'||r.analysis?'Business report':'Arrival forecast';}
function reportBatch(r) {
  const b=state.batches.find(item=>item.id===r.dataset_id);
  return [b?sourceLabel(b):'',r.dataset_name||r.analysis?.dataset_name||b?.name||'Booking batch'].filter(Boolean).join(' · ');
}
function reportTable() {
  if(!state.reports.length) return empty('No saved reports yet','Save the current analysis to start your report library.');
  return table(['Report','Created','Actions'],state.reports.map(r=>{
    const name=reportBatch(r);
    return [`<strong>${escapeHtml(reportTitle(r))}</strong><small>${escapeHtml(r.hotel||'All properties')} · ${escapeHtml(name)}</small>`,escapeHtml(date(r.created_at)),`<div class="row-actions"><a class="table-action" href="#/reports/saved/${encodeURIComponent(r.id)}">Open ${icon('arrow-up-right',13)}</a><a class="table-action" href="/api/analysis/reports/${encodeURIComponent(r.id)}/export" aria-label="Export ${escapeHtml(reportTitle(r))}">${icon('download',14)}</a></div>`];
  }));
}
function savedCard(r) {
  if(!r) return '';
  const a=r.analysis;
  if(!a) return panel('Saved arrival forecast',reportBatch(r)+' · '+date(r.created_at),`<p class="report-summary">${escapeHtml(r.summary)}</p>${link('/desk.html#/reports/'+r.id,'Open detailed forecast','navy')}${link('#/reports','Back to library','text-link')}`);
  const savedScope=[reportBatch(r),dateRange(a.days?.[0]?.arrival_date,a.days?.at(-1)?.arrival_date),filterText(a.filters||{})].filter(Boolean).join(' · ');
  return `<section class="panel saved-report"><div class="panel-head"><div><p class="overline dark">${icon('book-open',15)} SAVED REPORT</p><h2>${escapeHtml(reportTitle(r))}</h2><p>${escapeHtml(r.hotel||'All properties')} · ${escapeHtml(date(r.created_at))}</p></div>${link('#/reports','Back to library','soft','arrow-right')}</div><p class="report-summary">${escapeHtml(r.summary)}</p><p class="saved-scope">${escapeHtml(savedScope)}</p>${kpis(a)}${r.assistant?answerBlock(r.assistant):''}<div class="report-links">${link('/api/analysis/reports/'+encodeURIComponent(r.id)+'/export','Export HTML','navy','download')}${button('print','Print summary / PDF','soft','file-text')}</div>${panel('Forecast ledger','Snapshot at time of saving',table(['Arrival date','Property','Total bookings','Active bookings','Expected arrivals'],(a.days||[]).map(d=>[date(d.arrival_date),escapeHtml(d.hotel),num(d.bookings),num(d.eligible),num(d.expected)])))}</section>`;
}
function uploadPanel() {
  const u=state.upload;
  const uploadStatus=u?`<div class="validation ${u.failed?'failed':''}" role="${u.failed?'alert':'status'}">${icon(u.failed?'triangle-alert':'circle-check',16)}<span>${escapeHtml(u.message)}</span>${u.selectId?`<button type="button" class="button soft" data-batch="${escapeHtml(u.selectId)}">Open imported batch</button>`:''}</div>`:'';
  return `<section class="panel import-panel"><div class="panel-head"><div><h2>Import booking data</h2><p>Use one row per booking in a UTF-8 CSV, up to 5 MB and 25,000 bookings.</p></div>${icon('upload-cloud',24)}</div>
  <div class="classroom-sample"><p><strong>Try a small example</strong><br>16 corporate bookings from City Hotel and Resort Hotel, 4–6 June 2017.</p><div class="report-links">${downloadExample}<button type="button" class="button text-link" data-example="${classroomExample}">Open example in dashboard ${icon('arrow-right',14)}</button></div></div>
  <form id="upload-form"><label class="drop-zone" id="drop-zone" for="csv-file">${icon('upload-cloud',28)}<strong>Drop your CSV here</strong><span id="file-label">${escapeHtml(selectedFile?.name||'or choose a file')}</span><input id="csv-file" type="file" accept=".csv,text/csv"></label>
  <div class="upload-actions"><div class="templates"><a href="/templates/arrival-snapshot.csv" download="arrival-snapshot.csv">Snapshot template</a><a href="/templates/booking-history.csv" download="booking-history.csv">History template</a></div><button class="button gold" type="submit">Import CSV ${icon('arrow-right',14)}</button></div></form>${uploadStatus}
  <details class="format-guide"><summary>Supported CSV formats</summary><p><strong>Arrival snapshot.</strong> Include hotel, arrival_date, lead_time and previous_cancellations. Add actual_arrival (0 or 1) for known outcomes.</p><p><strong>Booking history.</strong> Add status, status_date, adr, market_segment, distribution_channel and customer_type to the snapshot columns.</p><p>Use City Hotel or Resort Hotel and ISO dates (YYYY-MM-DD). Keep the column names in the template.</p></details></section>`;
}
function exampleButton(kind='soft') {
  return `<button type="button" class="button ${kind}" data-example="0">${icon('database',16)} Use official example</button>`;
}
function onboarding() {
  return `<div class="reports-grid onboarding">${uploadPanel()}<section class="panel example-intro"><div><span class="feature-icon">${icon('database',24)}</span><h2>Explore the official example</h2><p>Try the summer operations ledger with bookings from City Hotel and Resort Hotel, June to August 2017.</p></div>${exampleButton()}</section></div>${state.dataset?link('#/'+page,'Keep current batch','text-link'):''}`;
}
function reports() {
  const history=state.batches.length?table(['Dataset','Rows','Imported','Scope'],state.batches.map(b=>[`<strong>${escapeHtml(batchLabel(b))}</strong><small>${sourceLabel(b)} · ${b.kind==='history'?'Historical bookings':'Arrival snapshot'}</small>`,num(b.rows),date(b.created_at),b.id===state.dataset?'<span class="selected-tag">Selected</span>':`<button class="table-action" data-batch="${escapeHtml(b.id)}">Select ${icon('arrow-right',13)}</button>`])):empty('No booking batches','Import a CSV or select an official example below.');
  return `${reportId?(state.saved?savedCard(state.saved):''):''}<div class="reports-grid">${uploadPanel()}<section class="panel"><div class="panel-head"><div><h2>Report library</h2><p>Reopen a saved forecast or business analysis.</p></div>${icon('files',21)}</div>${reportTable()}${state.data?`<div class="card-actions">${button('save','Save current report','navy','save')}</div>`:''}</section></div>
  ${panel('Import history','Choose a batch to update the workspace.',history)}
  ${panel('Official examples','Choose a historical batch or replay a next-day arrival forecast.',`<div class="samples">${samples.map(([file,title,desc,tag],i)=>`<button class="sample" type="button" data-example="${i}"><span>${icon(i===0?'database':'calendar-days',16)}${tag}</span><strong>${title}</strong><small>${desc}</small>${icon('arrow-up-right',16)}</button>`).join('')}</div>`)}`;
}

function dayUrl(hotel,day) {
  const query=new URLSearchParams({...state.filters,row_hotel:hotel});
  return `#/overview/day/${encodeURIComponent(state.dataset)}/${encodeURIComponent(day)}?${query}`;
}
function dailyView() {
  if(dayDetail.loading) return state.error?'':loading();
  const days=state.data?.days.filter(d=>d.hotel===dayDetail.hotel && d.eligible) || [];
  const index=days.findIndex(d=>d.arrival_date===dayDetail.date);
  const d=days[index];
  if(!d) return panel('Daily briefing','',empty('No daily forecast in this scope','Return to the overview to choose an eligible reservation date.')+link('#/overview','Back to overview','soft'));
  const previous=days[index-1],next=days[index+1],known=Number.isFinite(d.actual);
  const comparison=known && dayDetail.reveal ? `The forecast missed by ${num(Math.abs(d.expected-d.actual))} bookings. The baseline missed by ${num(Math.abs(d.baseline-d.actual))}.` : known ? 'Reveal recorded arrivals to compare the forecast with the outcome.' : 'Complete recorded outcomes are unavailable for this date and scope.';
  return `<article class="panel daily-brief"><div class="panel-head"><div><p class="overline dark">${icon('calendar-check',16)} FRONT DESK BRIEFING</p><h2>${escapeHtml(date(d.arrival_date))}</h2><p>${escapeHtml(d.hotel)} · ${escapeHtml(batch()?.name||'Booking batch')}</p></div>${link('#/overview','Back to overview','soft')}</div>
    <p class="daily-scope">Selection · ${escapeHtml(filterText()||'All dates and booking segments')}</p>
    <div class="metrics">${metric('Expected arrivals',num(d.expected),'Eligible bookings','calendar-check')}${metric('Active bookings',num(d.eligible),'On the prior evening','bed-double')}${metric('Historical baseline',num(d.baseline),'Expected bookings','trending-up')}${metric('Actual arrivals',dayDetail.reveal?num(d.actual):'—',known?(dayDetail.reveal?'Recorded outcome':'Outcome hidden'):'Outcome unavailable','users')}</div>
    <h3>Shift handover</h3><p>Prepare for about ${num(Math.round(d.expected))} arriving reservations. Keep ${num(d.eligible)} active bookings on the arrivals list for this scope. Allow separately for walk-ins and same-day bookings.</p>
    <h3>Forecast check</h3><p>${escapeHtml(comparison)}</p><div class="report-links">${known?button('toggle-actual',dayDetail.reveal?'Hide actuals':'Reveal actuals','soft','calendar-days'):''}${button('print','Print briefing','navy','file-text')}</div>
    <div class="day-links">${previous?link(dayUrl(d.hotel,previous.arrival_date),'Previous date','text-link','calendar-days'):'<span></span>'}${next?link(dayUrl(d.hotel,next.arrival_date),'Next date','text-link'):'<span></span>'}</div>
    <button type="button" class="table-action legacy-entry" data-legacy-day="${escapeHtml(d.arrival_date)}" data-hotel="${escapeHtml(d.hotel)}">Open full-property replay in Arrival Desk ${icon('arrow-up-right',14)}</button></article>`;
}
async function loadDayScope(token) {
  const detail=dayDetail;
  if(!detail) return;
  const keys=['hotel','date_from','date_to','market_segment','distribution_channel','customer_type'];
  const filters={};
  for(const key of keys) if(detail.query.get(key)) filters[key]=detail.query.get(key);
  if(!state.batches.some(b=>b.id===detail.dataset)) throw new Error('This booking batch is unavailable.');
  const same=state.dataset===detail.dataset && keys.every(k=>state.filters[k]===filters[k]) && state.data;
  if(!same) {
    const data=await json('/api/analysis/overview',body({dataset_id:detail.dataset,filters}));
    if(token!==routeVersion) return;
    state.dataset=detail.dataset;state.data=data;state.filters=filters;resetConversation();storeSet('dataset',detail.dataset);
  }
  detail.loading=false;
}
function render() {
  charts.splice(0).forEach(c=>c.dispose());
  observer?.disconnect();
  const focusId=document.activeElement?.id;
  const scroll=el('question')?.selectionStart;
  if(page==='home') el('site').innerHTML=landing();
  else {
    let content='';
    if(dayDetail) content=dailyView();
    else if(page==='reports' && (state.ready || state.saved)) content=reports();
    else if(state.ready && (!state.dataset || choosingData())) content=onboarding();
    else if(state.data) content=page==='overview'?overview(state.data):page==='analytics'?analytics(state.data):page==='planning'?planningView(state.data):assistant();
    else if(!state.error) content=loading();
    el('site').innerHTML=`<div class="workspace">${sidebar()}<div class="work-main">${topbar()}<main id="main-content" tabindex="-1">${banner()}${state.ready&&!reportId?dataScope(!dayDetail && !choosingData() && page!=='reports'):''}${errorBox()}<div class="work-content">${content}</div></main><footer class="workspace-footer">Hotel Intelligence Platform <span>Hotel business analytics</span></footer></div></div>`;
  }
  document.title=(page==='home'?'Hotel Intelligence Platform':pages[page][0]+' · Hotel Intelligence Platform');
  const picker=el('csv-file');
  if(picker && selectedFile) {
    const transfer=new DataTransfer();
    transfer.items.add(selectedFile);picker.files=transfer.files;
  }
  if(dayDetail) document.querySelectorAll('.top-controls select').forEach(x=>{x.disabled=true;});
  if(state.busy) {
    document.querySelectorAll('#site button,#site select,#site input,#site textarea').forEach(x=>{x.disabled=true;});
    el('site').setAttribute('aria-busy','true');
  } else el('site').removeAttribute('aria-busy');
  if(state.data && !dayDetail && !choosingData() && (page==='overview'||page==='analytics')) {
    const canvas=document.querySelector('.plot');
    const data=state.data;
    const isCurrent=()=>canvas.isConnected && state.data===data;
    if(canvas) loadChartLibrary().then(()=>{
      if(!isCurrent()) return;
      charts.push(...PlatformCharts.mount(data));
      observer=new ResizeObserver(()=>charts.forEach(c=>c.resize()));
      charts.forEach(c=>observer.observe(c.getDom()));
    }).catch(()=>{if(isCurrent()) status('Charts could not load. Expand the chart data tables or refresh to retry.');});
  }
  if(focusId && el(focusId)) {
    el(focusId).focus({preventScroll:true});
    if(focusId==='question' && typeof scroll==='number') el(focusId).setSelectionRange(scroll,scroll);
  }
}
let chartLibrary;
function loadChartLibrary() {
  if(window.echarts) return Promise.resolve();
  if(!chartLibrary) chartLibrary=new Promise((resolve,reject)=>{
    const script=document.createElement('script');
    script.src='/echarts.common.min.js?v=55974cf42cc1';
    script.onload=resolve;
    script.onerror=()=>{chartLibrary=null;script.remove();reject(new Error('Chart library unavailable.'));};
    document.head.appendChild(script);
  });
  return chartLibrary;
}
let initialRequest;
function ready() {
  if(!initialRequest) initialRequest=init().catch(err=>{initialRequest=null; throw err;});
  return initialRequest;
}
async function route() {
  const token=++routeVersion;
  const path=location.hash.split('?')[0].replace(/^#\/?/,'');
  if(/^reports\/[a-f0-9]{32}(?:\/days\/\d{4}-\d{2}-\d{2})?$/.test(path)||path==='history') {
    location.replace('/desk.html'+location.hash); return;
  }
  const match=/^reports\/saved\/([a-f0-9]{32})$/.exec(path);
  const daily=/^overview\/day\/([a-f0-9]{32})\/(\d{4}-\d{2}-\d{2})$/.exec(path);
  const newPage=daily?'overview':match?'reports':Object.hasOwn(pages,path)?path:'home';
  if(path==='main-content') { el('main-content')?.focus(); return; }
  const focus=!!el('main-content');
  page=newPage; reportId=match?match[1]:''; state.saved=null; state.error='';
  const query=new URLSearchParams(location.hash.split('?')[1]);
  dayDetail=daily?{dataset:daily[1],date:daily[2],hotel:query.get('row_hotel'),query,reveal:false,loading:true}:null;
  render();
  if(focus) el('main-content')?.focus({preventScroll:true});
  window.scrollTo(0,0);
  if(page==='home') return;
  const id=reportId;
  try {
    if(id) {
      const [saved,workspace]=await Promise.allSettled([json('/api/analysis/reports/'+id),ready()]);
      if(token!==routeVersion) return;
      if(saved.status==='fulfilled') state.saved=saved.value; else announceFailure(saved.reason);
      if(workspace.status==='rejected') announceFailure(workspace.reason);
    } else {
      await ready();
      if(token!==routeVersion) return;
      if(page==='overview' && query.get('example')==='0') {await useExample(0);return;}
      if(page==='planning' && query.get('example')==='0') {
        const sample=await ensureSample('operations-summer.csv');
        if(token!==routeVersion) return;
        await switchBatch(sample.id,'Resort Hotel');
        if(token!==routeVersion) return;
        planScope=JSON.stringify(scope());
        const requestedDate=query.get('date');
        const targetDate=state.data.days.some(d=>d.arrival_date===requestedDate)?requestedDate:'2017-08-10';
        planSelection=JSON.stringify(['Resort Hotel',targetDate]);
        planFull=true; planResult=null;
        await compareStaffForecasts();
      }
      if(dayDetail) await loadDayScope(token);
    }
  } catch(err) { if(token===routeVersion) announceFailure(err); }
  if(token===routeVersion) render();
}
let selectedFile=null;
async function compareStaffForecasts() {
  const [hotel,arrival_date]=JSON.parse(planSelection);
  const selected=planScope, selection=planSelection;
  const result=await json('/api/analysis/staff-plan',body({...scope(),hotel,arrival_date,full_property:planFull}));
  if(selected===planScope && selection===planSelection) planResult=result;
}
function choosingData() {return new URLSearchParams(location.hash.split('?')[1]).has('import');}
async function run(work,label='Updating workspace…') {
  if(state.busy) return;
  state.busy=label; state.error=''; status(label); render();
  try { await work(); }
  catch(err) { announceFailure(err); status(state.error); }
  finally { state.busy=''; if(el('toast').textContent===label) status(''); render(); }
}
async function useExample(i) {
  const [file, , , ,preferred]=samples[i];
  const destination=['overview','planning','analytics','assistant'].includes(page)?page:'overview';
  await ready();
  const saved=await ensureSample(file);
  await switchBatch(saved.id,preferred??state.profile);
  state.upload=null;
  location.hash='/'+destination;
  status('Official example selected.');
}
async function saveReport(answer=false) {
  const detail=await json('/api/analysis/business-reports',body({...scope(),...(answer?{answer_id:state.answer.answer_id}:{})}));
  state.reports=[detail,...state.reports.filter(r=>r.id!==detail.id)];
  status('Report saved.'); location.hash='/reports/saved/'+detail.id;
}
async function openDay(hotel,day) {
  let report=state.reports.find(r=>r.dataset_id===state.dataset && r.hotel===hotel && r.type!=='business');
  if(report) {
    report=await json('/api/analysis/reports/'+report.id);
    if(!report.days||report.analysis) report=null;
  }
  if(!report) {
    report=await json('/api/analysis/reports',body({dataset_id:state.dataset,hotel}));
    state.reports.unshift(report);
  }
  location.href='/desk.html#/reports/'+encodeURIComponent(report.id)+'/days/'+encodeURIComponent(day);
}
async function ask(question) {
  const text=question.trim();
  if(state.busy) return;
  if(!text || [...text].length>600) {
    state.askError='Enter a question between 1 and 600 characters.';render();el('question')?.focus();return;
  }
  state.question=text;
  state.askError='';
  const chat=state.chat, previous=chat.at(-1)?.turn_id;
  await run(async()=>{
    try {
      const reply=await json('/api/analysis/assistant',body({...scope(),question:text,...(previous?{previous_turn_id:previous}:{})}));
      if(state.chat!==chat) return;
      const entry={...reply,question:text};
      state.answer=entry; chat.push(entry); state.question='';
      status(reply.status==='clarify'?'Choose a reply or type a follow-up.':'Reply ready.');
    } catch(err) {
      if(state.chat!==chat) return;
      if(err.code==='conversation_changed') {
        resetConversation();state.question=text;
        state.askError='The previous conversation is no longer available. Your question is ready to send in a new conversation.';
      } else state.askError=err.message+' Your question is ready to send again.';
      status(state.askError);
    }
  },'Preparing your reply…');
  if(page==='assistant' && (state.askError || state.answer?.question===text)) {
    el('question')?.focus({preventScroll:true});
    if(!state.askError) document.querySelector('.chat-entry:last-child')?.scrollIntoView({behavior:'smooth',block:'nearest'});
  }
}
document.addEventListener('click',event=>{
  const a=event.target.closest('button,a');
  if(!a) return;
  if(a.matches('.skip')) {event.preventDefault();el('main-content')?.focus();return;}
  if(a.dataset.day) {location.hash=dayUrl(a.dataset.hotel,a.dataset.day);return;}
  if(a.dataset.legacyDay) {run(()=>openDay(a.dataset.hotel,a.dataset.legacyDay),'Opening full-property replay…');return;}
  if(a.dataset.prompt!=null) {ask(prompts[Number(a.dataset.prompt)]);return;}
  if(a.dataset.followup!=null) {ask(a.dataset.followup);return;}
  if(a.dataset.example!=null) {
    if(page==='home') location.hash='/overview?example=0';
    else run(()=>useExample(Number(a.dataset.example)),'Loading sample dataset…');
    return;
  }
  if(a.dataset.batch) {run(async()=>{
    await switchBatch(a.dataset.batch,state.profile);
    state.upload=null;
    if(choosingData()) location.hash='/'+page;
    status('Booking batch selected.');
  });return;}
  switch(a.dataset.action) {
    case 'retry': run(async()=>{if(!state.ready) await ready();else if(state.dataset && !dayDetail) await readData();if(dayDetail) await loadDayScope(routeVersion);if(reportId) state.saved=await json('/api/analysis/reports/'+reportId);});break;
    case 'toggle-actual': dayDetail.reveal=!dayDetail.reveal;render();break;
    case 'reset': run(async()=>{state.filters=state.filters.hotel?{hotel:state.filters.hotel}:{};state.data=null;resetConversation();await readData();});break;
    case 'save': if(state.data) run(()=>saveReport(),'Saving report…');break;
    case 'save-answer': if(state.answer?.answer_id) run(()=>saveReport(true),'Saving briefing…');break;
    case 'print': window.print();break;
  }
});
document.addEventListener('input',event=>{
  if(event.target.id==='question') state.question=event.target.value;
});
document.addEventListener('change',event=>{
  const t=event.target;
  if(t.id==='plan-day' || t.id==='plan-full') {
    if(t.id==='plan-day') planSelection=t.value;
    else planFull=t.checked;
    planResult=null; render(); return;
  }
  if(t.id==='csv-file' && t.files.length) chooseFile(t.files[0]);
  if(t.id==='batch-picker' && t.value) {
    const id=t.value;
    run(async()=>{await switchBatch(id,state.profile);if(choosingData()) location.hash='/'+page;});
  }
  if(t.id==='property') {
    const hotel=t.value;
    run(async()=>{
      if(hotel) {await json('/api/profile',body({hotel},'PUT'));state.profile=hotel;}
      state.filters={...state.filters,hotel}; if(!hotel) delete state.filters.hotel;
      state.data=null;resetConversation();await readData();
    });
  }
});
function chooseFile(file) {
  selectedFile=file;state.upload=null;
  el('file-label').textContent=file.name;
  el('upload-form').parentElement.querySelector('.validation')?.remove();
}
document.addEventListener('dragover',e=>{ const drop=e.target.closest('#drop-zone'); if(drop){e.preventDefault();drop.classList.add('dragging');} });
document.addEventListener('dragleave',e=>e.target.closest('#drop-zone')?.classList.remove('dragging'));
document.addEventListener('drop',e=>{
  const zone=e.target.closest('#drop-zone');
  if(!zone) return;
  e.preventDefault();zone.classList.remove('dragging');
  if(!state.busy && e.dataTransfer.files.length) chooseFile(e.dataTransfer.files[0]);
});
document.addEventListener('submit',event=>{
  const form=event.target;
  if(form.getAttribute('action')==='/logout') return;
  event.preventDefault();
  if(form.id==='ask-form') {ask(el('question').value);return;}
  if(form.id==='staff-form') {
    run(compareStaffForecasts,'Comparing planning evenings…');return;
  }
  if(form.id==='filters') {
    const values=Object.fromEntries([...new FormData(form)].filter(([,v])=>v));
    if(values.date_from&&values.date_to&&values.date_from>values.date_to) {
      state.error='The end date must be on or after the start date.';render();return;
    }
    run(async()=>{
      state.filters={...(state.filters.hotel?{hotel:state.filters.hotel}:{}),...values};
      state.data=null;resetConversation();await readData();
    });return;
  }
  if(form.id==='upload-form') {
    const file=selectedFile;
    let problem='';
    if(!file) problem='Choose a booking CSV first.';
    else if(!/\.csv$/i.test(file.name)) problem='Choose a .csv file. Export your spreadsheet as a UTF-8 CSV.';
    else if(!file.size) problem='This CSV is empty. Include the column headers and at least one booking.';
    else if(file.size>5*1024*1024) problem='This file exceeds 5 MB. Split it into smaller CSV batches.';
    if(problem) {state.upload={failed:true,message:problem};render();el('csv-file')?.focus();return;}
    run(async()=>{
      let meta;
      try {
        meta=await uploadFile(file,file.name);
      } catch(err) {
        state.upload={failed:true,message:err.message};status(err.message);return;
      }
      state.batches.unshift(meta);
      state.upload={message:`${meta.name} · ${num(meta.rows)} rows validated and imported.`};
      selectedFile=null;
      try { await switchBatch(meta.id,state.profile); }
      catch(err) {
        state.upload={failed:true,selectId:meta.id,message:`${meta.name} was imported. ${err.message}`};
        status(state.upload.message);return;
      }
      if(choosingData()) location.hash='/'+page;
      status('Dataset imported and selected.');
    },'Validating booking file…');
  }
});
window.addEventListener('hashchange',route);
window.addEventListener('pageshow',event=>{if(event.persisted && page!=='home') location.reload();});
route();
