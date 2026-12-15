(() => {
  'use strict';
  const get = id => document.getElementById(id);
  const run = JSON.parse(get('lesson').textContent);
  const steps = [...document.querySelectorAll('article')];
  const tabs = [...document.querySelectorAll('[data-tab]')];
  const multiple = run.case === 'multiple';
  let step = 0;
  function show(i) {
    step = i;
    steps.forEach((el, n) => el.hidden = i !== n);
    tabs.forEach((el, n) => {
      el.classList.toggle('done', n < i);
      el.setAttribute('aria-pressed', String(n === i));
    });
    const fail = multiple || (i > 0 && !run.matched) || (i >= 2 && !run.passed);
    const terminal = document.querySelector('.terminal');
    terminal.dataset.state = fail ? 'stop' : (i ? 'ok' : 'ready');
    terminal.classList.toggle('turn', i === 2 && run.passed);
    let message = 'One face', detail = '5 landmarks';
    if (multiple) {
      message = 'Two faces'; detail = 'One person at a time';
    } else if (i === 1) {
      message = run.matched ? 'Roll 0001' : 'Unknown face';
      detail = run.matched ? 'Test Student' : 'No clear match';
    } else if (i === 2) {
      message = run.passed ? 'Turn complete' : run.matched ? 'Still waiting' : 'Paused';
      detail = run.passed ? 'Ready to check in' : 'No ticket issued';
    } else if (i === 3) {
      message = run.added ? 'Present' : run.passed ? 'Already in' : 'No entry';
      detail = run.time ? run.time + ' IST' : 'Review needed';
    }
    get('message').textContent = message;
    get('detail').textContent = detail;
    get('back').disabled = i === 0;
    get('forward').textContent = ['Compare faces →','Check movement →','See register →','Start again ↻'][i];
  }
  tabs.forEach((b,i) => b.onclick = () => show(i));
  get('back').onclick = () => show(Math.max(0,step-1));
  get('forward').onclick = () => show((step+1)%steps.length);
  show(0);
})();
