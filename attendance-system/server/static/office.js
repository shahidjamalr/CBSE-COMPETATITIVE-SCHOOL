// Keep name searches in the browser. Only the selected row number and date go to Flask.
(() => {
  const byId = id => document.getElementById(id);
  const form = document.querySelector('form.correction');
  if (form) {
    const arrival = form.elements.time;
    function toggleClock() {
      const present = form.elements.decision.value === 'Present';
      byId('time-field').hidden = !present;
      arrival.disabled = !present;
      arrival.required = present;
    }
    form.elements.decision.addEventListener('change', toggleClock);
    toggleClock();
  }

  const rows = [...document.querySelectorAll('#students tr')];
  if (!rows.length) return;
  const pageSize = 8;
  let page = Math.max(0, Math.floor(rows.findIndex(r => r.classList.contains('selected')) / pageSize));
  function render() {
    const search = byId('find').value.trim().toLowerCase();
    const subset = byId('subset').value;
    const start = page * pageSize;
    let count = 0;
    for (const row of rows) {
      const matches = (subset === 'all' || row.dataset[subset] === '1') &&
        row.cells[0].textContent.toLowerCase().includes(search);
      row.hidden = !matches || count < start || count >= start + pageSize;
      if (matches) count++;
    }
    byId('prev').disabled = !page;
    byId('next').disabled = start + pageSize >= count;
    byId('count').textContent = count
      ? (start + 1) + '–' + Math.min(start + pageSize, count) + ' of ' + count
      : 'No matching students';
  }
  for (const id of ['find', 'subset']) {
    byId(id).addEventListener('input', () => { page = 0; render(); });
  }
  byId('prev').addEventListener('click', () => { page--; render(); });
  byId('next').addEventListener('click', () => { page++; render(); });
  byId('filters').hidden = byId('pager').hidden = false;
  render();
})();
