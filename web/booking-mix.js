/* Reservation composition for the property and arrival dates in the current report. */
(() => {
  const dimensions = {
    lead: {
      name: 'Lead time',
      question: 'How far ahead did guests book?',
      groups: ['1–7 days', '8–30 days', '31–90 days', '91+ days']
    },
    cancellations: {
      name: 'Past cancellations',
      question: 'How many bookings have a prior cancellation on record?',
      groups: ['None recorded', 'One or more']
    },
    weekday: {
      name: 'Day of week',
      question: 'Which weekdays have the most active bookings per arrival date?',
      groups: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
    }
  };
  const count = new Intl.NumberFormat('en-GB');
  const percent = new Intl.NumberFormat('en-GB', {style: 'percent', maximumFractionDigits: 1});
  const mean = new Intl.NumberFormat('en-GB', {maximumFractionDigits: 1});

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function analyse(rows, dateMap, dimension, revealed) {
    const groups = dimensions[dimension].groups.map(name => ({name, bookings: 0, dates: 0, arrived: 0, known: 0}));
    if (dimension === 'weekday') {
      for (const weekday of dateMap.values()) groups[weekday].dates++;
    }
    for (const row of rows) {
      let index;
      if (dimension === 'weekday') index = dateMap.get(row.arrival_date);
      else if (dimension === 'cancellations') index = row.previous_cancellations > 0 ? 1 : 0;
      else if (row.lead_time <= 7) index = 0;
      else if (row.lead_time <= 30) index = 1;
      else if (row.lead_time <= 90) index = 2;
      else index = 3;
      const group = groups[index];
      group.bookings++;
      if (revealed && (row.actual_arrival === 0 || row.actual_arrival === 1)) {
        group.known++;
        group.arrived += row.actual_arrival;
      }
    }
    return groups;
  }

  function display(chart, rows, dateMap, dimension, revealed) {
    const spec = dimensions[dimension];
    const weekdays = dimension === 'weekday';
    const groups = analyse(rows, dateMap, dimension, revealed);
    const averages = groups.map(group => group.dates ? group.bookings / group.dates : 0);
    const peak = Math.max(1, ...averages);
    const question = element('h3', 'mix-question', spec.question);
    const list = element('ul', 'mix-chart');
    list.setAttribute('aria-label', weekdays ? 'Average bookings per observed date' : 'Share of active bookings');
    for (const [i, group] of groups.entries()) {
      const item = element('li', 'mix-row');
      item.dataset.mixIndex = String(i);
      const share = group.bookings / rows.length;
      const bar = element('span', 'mix-track');
      bar.setAttribute('aria-hidden', 'true');
      const fill = element('span', 'mix-fill');
      fill.style.width = ((weekdays ? averages[i] / peak : share) * 100) + '%';
      bar.append(fill);
      let detail = count.format(group.bookings) + (group.bookings === 1 ? ' booking' : ' bookings');
      if (weekdays) detail += ' · ' + group.dates + (group.dates === 1 ? ' date' : ' dates');
      const metric = weekdays ? (group.dates ? mean.format(averages[i]) + ' / day' : '—') : percent.format(share);
      item.append(element('span', 'mix-group', group.name), element('span', 'mix-count', detail),
        element('strong', 'mix-value', metric), bar);
      if (revealed && !weekdays) {
        let outcome = 'No bookings in this group.';
        if (group.bookings) {
          const result = group.known ? percent.format(group.arrived / group.known) + ' arrived' : 'Arrival rate unavailable';
          outcome = result + ' · ' + count.format(group.arrived) + '/' + count.format(group.known)
            + ' known · ' + count.format(group.bookings - group.known) + ' missing';
        }
        item.append(element('span', 'mix-outcome', outcome));
      }
      list.append(item);
    }
    chart.replaceChildren(question, list);
    if (weekdays) {
      chart.append(element('p', 'mix-footnote', 'Each average uses only arrival dates present in this batch. A dash marks a weekday with no recorded date.'));
    } else if (revealed) {
      const small = groups.some(group => group.known > 0 && group.known < 10);
      chart.append(element('p', 'mix-footnote', (small ? 'Some groups have fewer than ten known outcomes. ' : '') + 'Arrival rates describe this batch and exclude missing outcomes.'));
    }
  }

  window.renderBookingMix = function renderBookingMix(container, {rows, hotel, days, revealed}) {
    const title = element('h2', 'mix-title', 'Booking patterns');
    const dateMap = new Map(days.map(day => [
      day.arrival_date, (new Date(day.arrival_date + 'T12:00:00Z').getUTCDay() + 6) % 7
    ]));
    const scoped = Array.isArray(rows) ? rows.filter(row => row.hotel === hotel && dateMap.has(row.arrival_date)) : null;
    if (!scoped?.length) {
      container.replaceChildren(title, element('p', 'mix-scope', scoped
        ? 'There are no booking records for this hotel and period.' : 'Booking details are unavailable for this report.'));
      return;
    }
    const scope = element('p', 'mix-scope', hotel + ' · ' + count.format(scoped.length) + ' active bookings · '
      + dateMap.size + (dateMap.size === 1 ? ' arrival date' : ' arrival dates'));
    const controls = element('fieldset', 'mix-switch');
    controls.append(element('legend', 'mix-accessible', 'Group bookings by'));
    const chart = element('div', 'mix-body');
    const selected = container.dataset.dimension || 'lead';
    for (const [key, spec] of Object.entries(dimensions)) {
      const label = element('label', 'mix-option');
      const input = element('input', 'mix-accessible');
      input.type = 'radio';
      input.name = 'booking-dimension';
      input.value = key;
      input.checked = key === selected;
      input.addEventListener('change', () => {
        container.dataset.dimension = key;
        display(chart, scoped, dateMap, key, revealed);
      });
      label.append(input, element('span', '', spec.name));
      controls.append(label);
    }
    container.replaceChildren(title, scope, controls, chart);
    display(chart, scoped, dateMap, selected, revealed);
  };
})();
