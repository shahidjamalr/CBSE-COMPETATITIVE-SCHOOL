(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  let snapshot = JSON.parse($('snapshot').textContent);
  const {demo} = snapshot;
  const number = n => n.toLocaleString('en-IN');
  const fraction = ({present, total}) => total ? present / total : null;
  const percent = ratio => ratio === null ? '—' : +(100 * ratio).toFixed(1) + '%';
  const calendar = (day, options) => new Date(day + 'T12:00:00').toLocaleDateString('en-GB', options);
  const shortDate = day => calendar(day, {day:'numeric', month:'short'});
  const fullDate = day => calendar(day, {weekday:'short', day:'numeric', month:'short', year:'numeric'});
  const byName = new Intl.Collator('en-IN', {numeric:true, sensitivity:'base'});

  function node(tag, text, css) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (css) el.className = css;
    return el;
  }

  // Keep selections in local calendar dates. Midnight UTC can be a different day.
  function urlFor(path, day, useDemo = demo) {
    const url = new URL(path, location.origin);
    if (day) url.searchParams.set('date', day);
    if (useDemo) url.searchParams.set('demo', '1');
    return url;
  }
  const csvUrl = day => urlFor('/api/reports/attendance.csv', day);
  function openDay(day) {
    const url = urlFor('/dashboard', day === snapshot.today ? null : day);
    if (view !== 'overview') url.hash = view;
    location.assign(url);
  }

  function localTime(value, seconds = true) {
    const [h, m, s] = value.slice(-8).split(':');
    return (+h % 12 || 12) + ':' + m + (seconds ? ':' + s : '') + (+h < 12 ? ' AM' : ' PM');
  }
  let receivedAt = Date.now();
  function tick() {
    const clock = new Date('2000-01-01T' + snapshot.time + 'Z');
    clock.setTime(clock.getTime() + Date.now() - receivedAt);
    $('time').textContent = localTime(clock.toISOString().slice(11,19));
  }

  // Draw the luminous ring just once per change, independently of the 3D renderer.
  function drawMeter(value) {
    const ctx = $('gauge').getContext('2d');
    if (!ctx) return;
    ctx.setTransform(2,0,0,2,250,250);
    ctx.clearRect(-125,-125,250,250);
    const tau = Math.PI * 2;
    const top = -Math.PI / 2;
    function ring(r, width, color, start = top, length = tau) {
      ctx.beginPath();
      ctx.arc(0,0,r,start,start + length);
      ctx.lineWidth = width;
      ctx.strokeStyle = color;
      ctx.stroke();
    }
    const fill = ctx.createRadialGradient(-15,-55,10,0,0,108);
    fill.addColorStop(0,'#172f55');
    fill.addColorStop(.68,'#0d1e3c');
    fill.addColorStop(1,'#07152d');
    ctx.fillStyle = fill;
    ctx.beginPath();
    ctx.arc(0,0,106,0,tau);
    ctx.fill();
    ring(119,1,'#488aff52');
    ring(118,2,'#428ffc',top + .2,.64);
    ring(118,2,'#3487fa',top + Math.PI + .2,.64);
    for (let i=0; i<120; i++) {
      const a = i/120 * tau;
      ring(i%5 ? 111 : 109.4,i%5 ? 3 : 6,i%5 ? '#4278bacc' : '#91d1ff',a,.011);
    }
    ring(96,14,'#1d365d');
    ring(82,.8,'#3b6294');
    if (value) {
      const gradient = ctx.createLinearGradient(-90,95,65,-92);
      gradient.addColorStop(0,'#5557ff');
      gradient.addColorStop(.47,'#168aff');
      gradient.addColorStop(.93,'#33ecff');
      gradient.addColorStop(1,'#8efaff');
      ctx.lineCap = 'round';
      ctx.shadowColor = '#008cffbd';
      ctx.shadowBlur = 25;
      ring(96,13,gradient,top,value*tau);
      ctx.shadowBlur = 0;
      ring(100,1.3,'#ffffff55',top,value*tau);
      ctx.lineCap = 'butt';
    }
  }

  function summary() {
    const current = snapshot.trend.at(-1);
    const rate = fraction(current);
    $('rate').textContent = percent(rate);
    $('total').textContent = number(current.total);
    $('present').textContent = number(current.present);
    $('absent').textContent = number(current.total - current.present);
    drawMeter(rate);
    $('day').value = snapshot.date;
    $('day').max = snapshot.today;
    $('today').hidden = snapshot.date === snapshot.today;
    $('date-label').textContent = fullDate(snapshot.date);
    $('export').href = csvUrl(snapshot.date);
    $('export').title = 'Download all students for ' + fullDate(snapshot.date);
  }

  // No student-supplied string is ever interpreted as HTML.
  let page = 1, sort = 'marked_at', direction = -1, view = '';
  function makeRow(row) {
    const tr = node('tr');
    const student = tr.insertCell();
    const identity = node('div', undefined, 'person');
    const names = row.name.split(/\s+/);
    const initials = names.length > 1 ? [names[0],names.at(-1)] : names;
    const avatar = node('span', initials.map(word => Array.from(word)[0]).join('').toUpperCase(), 'avatar');
    avatar.setAttribute('aria-hidden','true');
    const hue = Array.from(row.roll).reduce((n,c) => (n * 31 + c.codePointAt(0)) % 7, 0);
    avatar.style.setProperty('--hue',[213,268,166,32,328,185,241][hue]);
    const name = node('span', row.name);
    name.append(node('small','Roll ' + row.roll));
    identity.append(avatar, name);
    student.append(identity);
    tr.insertCell().textContent = row.roll;
    const time = tr.insertCell();
    time.textContent = row.marked_at ? localTime(row.marked_at) : '—';
    if (row.marked_at) time.title = row.marked_at;
    tr.insertCell().append(node('span',row.status,'pill ' + row.status.toLowerCase()));
    return tr;
  }

  function showRows(reset = false) {
    const query = $('search').value.trim().toLocaleLowerCase();
    const filter = $('status').value;
    const rows = snapshot.rows.filter(row =>
      (filter === 'All' || row.status === filter) &&
      (!query || (row.name + ' ' + row.roll).toLocaleLowerCase().includes(query)));
    rows.sort((a,b) => direction * byName.compare(a[sort],b[sort]) || byName.compare(a.roll,b.roll));
    document.querySelectorAll('[data-sort]').forEach(button => {
      const th = button.parentElement;
      if (sort === button.dataset.sort) th.setAttribute('aria-sort', direction === 1 ? 'ascending' : 'descending');
      else th.removeAttribute('aria-sort');
    });

    const size = view === 'students' ? 15 : 6;
    const pages = Math.max(1, Math.ceil(rows.length/size));
    page = reset ? 1 : Math.max(1,Math.min(pages,page));
    const start = (page-1)*size;
    const slice = rows.slice(start,start+size);
    $('records').replaceChildren(...slice.map(makeRow));
    $('previous').disabled = page === 1;
    $('next').disabled = page === pages;
    $('count').textContent = rows.length === 1 ? '1 student' : number(start+1) + '–' + number(start+slice.length) + ' of ' + number(rows.length) + ' students';
    $('page').textContent = page + ' / ' + pages;
    $('list').hidden = !rows.length;
    $('empty').hidden = !!rows.length;
    if (!rows.length) {
      const enrolled = snapshot.rows.length > 0;
      const today = snapshot.date === snapshot.today;
      $('empty-title').textContent = enrolled ? 'No matching students' : today ? 'No students enrolled yet' : 'No enrollments by this date';
      $('empty-info').textContent = enrolled ? 'Try another name, roll number or status.' :
        today ? 'Enroll a student in the Java camera preview to start tracking check-ins.' : 'Select a later date to view the roster.';
      $('clear').hidden = !enrolled;
      $('try-demo').hidden = enrolled || demo;
    }
  }

  // Build a smooth line that stays between adjacent data points. Unknown days
  // break the line rather than reporting a misleading 0% attendance rate.
  function showTrend() {
    const chart = $('chart');
    const days = snapshot.trend.slice(-Number($('range').value));
    const last = days.length-1;
    const x = i => i * 100/last;
    const y = d => 100 * (1 - fraction(d));
    chart.replaceChildren();
    $('chart-dates').textContent = shortDate(days[0].date) + ' – ' + shortDate(days[last].date);
    for (let n=0; n<=100; n+=25) {
      const grid = node('div',undefined,'gridline');
      grid.style.bottom = n + '%';
      grid.append(node('span',n + '%'));
      chart.append(grid);
    }
    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('viewBox','0 0 100 100');
    svg.setAttribute('preserveAspectRatio','none');
    svg.setAttribute('aria-hidden','true');
    svg.innerHTML = '<defs><linearGradient id="wash" x1="0" y1="0" x2="0" y2="1">' +
      '<stop stop-color="#278cff" stop-opacity=".45"/><stop offset="1" stop-color="#2267eb" stop-opacity=".01"/>' +
      '</linearGradient></defs>';
    chart.append(svg);
    let line = '', start = 0;
    days.forEach((d,i) => {
      if (last === 6 || [0,1,2,3,4].some(n => Math.round(last*n/4) === i)) {
        const tick = node('span', last === 6 ? calendar(d.date,{weekday:'short'}) : shortDate(d.date),'xlabel');
        tick.style.left = x(i) + '%';
        chart.append(tick);
      }
      if (!d.total) return;
      if (!line) {
        start = i;
        line = 'M' + x(i) + ',' + y(d);
      } else {
        const middle = (x(i) + x(i-1)) / 2;
        line += ' C' + middle + ',' + y(days[i-1]) + ' ' + middle + ',' + y(d) + ' ' + x(i) + ',' + y(d);
      }
      if (!days[i+1]?.total) {
        const area = document.createElementNS(svg.namespaceURI,'path');
        area.setAttribute('d',line + ' L' + x(i) + ',100 ' + x(start) + ',100 Z');
        area.setAttribute('fill','url(#wash)');
        const path = document.createElementNS(svg.namespaceURI,'path');
        path.setAttribute('d',line);
        path.setAttribute('fill','none');
        path.setAttribute('stroke','#449eff');
        path.setAttribute('stroke-width','3');
        path.setAttribute('vector-effect','non-scaling-stroke');
        svg.append(area,path);
        line = '';
      }
      const point = node('button',undefined,'point');
      point.style.left = x(i) + '%';
      point.style.width = Math.min(10,100/last) + '%';
      point.style.setProperty('--y',(5+y(d))/1.1 + '%');
      if (last > 6) point.style.setProperty('--diameter',last > 13 ? '2px' : '4px');
      const desc = shortDate(d.date) + ' · ' + percent(fraction(d));
      point.setAttribute('aria-label',desc + ', ' + d.present + ' of ' + d.total + ' present. Open day');
      const tip = node('span',desc);
      tip.append(node('br'), node('b',d.present + ' of ' + d.total + ' present'));
      if (x(i) < 20) tip.style.left = '0';
      if (x(i) > 80) tip.style.right = '0';
      point.append(tip);
      point.addEventListener('click',() => openDay(d.date));
      chart.append(point);
    });
    const eligible = days.filter(day => day.total);
    $('trend-summary').hidden = !eligible.length;
    if (!eligible.length) {
      chart.append(node('div','No enrollment data','no-history'));
      return;
    }
    const average = eligible.reduce((sum,d) => sum + fraction(d),0) / eligible.length;
    const best = eligible.reduce((a,b) => fraction(b) >= fraction(a) ? b : a);
    $('average').textContent = percent(average);
    $('average').title = 'Average across ' + eligible.length + ' calendar days with enrolled students';
    $('peak').textContent = percent(fraction(best));
    $('peak').append(node('small',shortDate(best.date)));
  }

  function showReports() {
    $('history-label').textContent = '30 days ending ' + shortDate(snapshot.date);
    const rows = snapshot.trend.slice().reverse().map(entry => {
      const tr = node('tr');
      const link = node('a',shortDate(entry.date),'link');
      link.href = urlFor('/dashboard',entry.date);
      link.title = 'View ' + fullDate(entry.date);
      tr.insertCell().append(link);
      tr.insertCell().textContent = number(entry.total);
      tr.insertCell().textContent = number(entry.present);
      tr.insertCell().textContent = number(entry.total-entry.present);
      const ratio = fraction(entry);
      const rate = node('div',undefined,'day-rate');
      const bar = node('i');
      bar.style.setProperty('--rate',ratio === null ? '0%' : percent(ratio));
      rate.append(bar,percent(ratio));
      tr.insertCell().append(rate);
      const csv = node('a',undefined,'link');
      csv.setAttribute('aria-label','Export CSV for ' + fullDate(entry.date));
      csv.href = csvUrl(entry.date);
      csv.download = '';
      csv.append($('export').querySelector('svg').cloneNode(true));
      tr.insertCell().append(csv);
      return tr;
    });
    $('days').replaceChildren(...rows);
  }

  function navigate() {
    view = ['#students','#reports'].includes(location.hash) ? location.hash.slice(1) : 'overview';
    const overview = view === 'overview';
    document.querySelectorAll('nav a').forEach(link => {
      if (link.hash === (overview ? '#home' : '#' + view)) link.setAttribute('aria-current','page');
      else link.removeAttribute('aria-current');
    });
    $('page-title').textContent = {overview:'Attendance dashboard',students:'Students',reports:'Attendance reports'}[view];
    $('overview').hidden = $('trend').hidden = !overview;
    $('panels').hidden = view === 'reports';
    $('panels').classList.toggle('full', !overview);
    $('history').hidden = view !== 'reports';
    $('roster-title').textContent = overview ? 'Attendance log' : 'Student register';
    sort = overview ? 'marked_at' : 'roll';
    direction = overview ? -1 : 1;
    showRows(true);
    if (view === 'reports') showReports();
    window.scrollTo(0,0);
  }

  // Poll only the live current day. Keep the last good data during an outage
  // and never silently replace it with zeros or with sample records.
  let refreshing = false;
  async function refresh() {
    if (refreshing || demo || document.hidden || snapshot.date !== snapshot.today) return;
    refreshing = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 6000);
    try {
      const response = await fetch('/api/dashboard', {cache:'no-store',signal:controller.signal});
      if (response.status === 401) {
        location.replace('/login');
        return;
      }
      if (!response.ok) throw new Error('Dashboard unavailable');
      const next = await response.json();
      if (next.demo !== false || !Array.isArray(next.rows) || !next.trend?.length) throw new Error('Unexpected response');
      const changed = snapshot.date !== next.date || JSON.stringify(snapshot.rows) !== JSON.stringify(next.rows)
        || JSON.stringify(snapshot.trend) !== JSON.stringify(next.trend);
      snapshot = next;
      receivedAt = Date.now();
      if (changed) {
        summary();
        showRows();
        showTrend();
        if (view === 'reports') showReports();
        if (location.search.includes('date=')) history.replaceState(null,'',location.pathname + location.hash);
      }
      $('warning').hidden = true;
      $('mode').closest('label').classList.remove('offline');
      $('mode').options[0].textContent = 'Live';
      syncLabel();
    } catch {
      $('warning-text').textContent = 'Connection lost. Showing the last update from ' + localTime(snapshot.time) + '. Check Flask in Terminal 1.';
      $('warning').hidden = false;
      $('mode').closest('label').classList.add('offline');
      $('mode').options[0].textContent = 'Offline';
      $('sync').textContent = 'Updates paused';
    } finally {
      clearTimeout(timeout);
      refreshing = false;
    }
  }
  function syncLabel() {
    $('sync').textContent = demo ? 'Demo preview' : snapshot.date === snapshot.today ?
      'Updated at ' + localTime(snapshot.time) : 'Historical report';
  }

  $('day').addEventListener('change',e => {
    if (e.target.validity.valid && e.target.value) openDay(e.target.value);
    else e.target.value = snapshot.date;
  });
  $('day').addEventListener('click',event => {
    // Some embedded browsers expose showPicker but only allow native input.
    try {
      if (event.target.showPicker) {
        event.target.showPicker();
        event.preventDefault();
      }
    } catch { /* Use the native click. */ }
  });
  $('today').onclick = () => openDay(snapshot.today);
  $('mode').onchange = event => {
    const target = urlFor('/dashboard',null,event.target.value === 'demo');
    target.hash = location.hash;
    location.assign(target);
  };
  $('search').oninput = $('status').onchange = () => showRows(true);
  $('clear').onclick = () => {
    $('search').value = '';
    $('status').value = 'All';
    showRows(true);
  };
  $('next').onclick = () => {page++; showRows()};
  $('previous').onclick = () => {page--; showRows()};
  for (const button of document.querySelectorAll('[data-sort]')) {
    button.onclick = () => {
      direction = sort === button.dataset.sort ? -direction : 1;
      sort = button.dataset.sort;
      showRows(true);
    };
  }
  for (const button of document.querySelectorAll('[data-status]')) {
    button.onclick = () => {
      $('search').value = '';
      $('status').value = button.dataset.status;
      showRows(true);
      $('roster').scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant':'smooth'});
    };
  }
  $('range').onchange = showTrend;
  $('retry').onclick = refresh;
  $('fullscreen').hidden = !document.fullscreenEnabled;
  $('fullscreen').onclick = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch { $('fullscreen').hidden = true }
  };
  document.addEventListener('fullscreenchange',() => {
    const expanded = !!document.fullscreenElement;
    const label = expanded ? 'Exit full screen' : 'Enter full screen';
    $('fullscreen').title = label;
    $('fullscreen').setAttribute('aria-label',label);
    $('fullscreen').querySelector('use').setAttribute('href',expanded ? '#i-collapse' : '#i-expand');
  });
  window.addEventListener('hashchange',navigate);
  window.addEventListener('pageshow',event => {
    // Restored form state must match the source and day actually on screen.
    $('mode').value = demo ? 'demo' : 'live';
    $('day').value = snapshot.date;
    if (event.persisted && !demo) {
      location.reload();
      return;
    }
    if (event.persisted) {
      showRows();
      showTrend();
      refresh();
    }
  });
  document.addEventListener('visibilitychange',refresh);
  summary();
  showTrend();
  navigate();
  syncLabel();
  tick();
  setInterval(tick,1000);
  setInterval(refresh,10000);
})();
