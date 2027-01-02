(function () {
  var root = document.getElementById('exam'), stage = document.getElementById('stage'), next = document.getElementById('next');
  var bar = root.querySelector('.bar'), foot = root.querySelector('.foot'), offline = root.querySelector('.offline');
  var token = root.querySelector('[name=csrfmiddlewaretoken]').value;
  var q = null, value = null, endsAt = 0, ticker = 0, sending = false, draft = null;
  var pv = document.getElementById('pv'), paused = false;   // المعاينة للمعلم فقط
  var LETTERS = ['أ', 'ب', 'ج', 'د', 'هـ', 'و', 'ز', 'ح', 'ط', 'ي'];
  var COLORS = ['#1D5FAF', '#0D8A5C', '#A65F12', '#6347A0', '#A8281E', '#0E6A7A', '#8A3D76', '#4B5A1E', '#3E4C8A', '#6B4508'];
  var KINDS = {choice: 'ضع دائرة حول رمز الإجابة الصحيحة', truefalse: 'صح أم خطأ؟', match: 'صل بين العمودين: اضغط عبارة ثم اضغط ما يقابلها', term: 'اختر المصطلح المناسب للعبارة'};

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function svg(path) { var t = document.createElement('template'); t.innerHTML = '<svg viewBox="0 0 50 50" aria-hidden="true"><path d="' + path + '"/></svg>'; return t.content.firstChild; }
  function post(body, signal) {
    return fetch(root.dataset.step, {method: 'POST', credentials: 'same-origin', signal: signal, headers: {'Content-Type': 'application/json', 'X-CSRFToken': token}, body: JSON.stringify(body)})
      .then(function (r) {
        if (r.status >= 500) throw new Error('server');
        return r.json().catch(function () { return {error: 'انتهت جلسة الدخول. أعد تحميل الصفحة وسجّل الدخول ثم أكمل الاختبار.'}; });
      });
  }
  // الخطوة الحاسمة تُعاد حتى تصل؛ والخادم هو من يحكم على الوقت.
  function send(body) {
    if (sending) return;
    sending = true; next.disabled = true; clearInterval(ticker);
    if (draft) { draft.abort(); draft = null; }
    (function attempt() {
      var ctl = new AbortController(), t = setTimeout(function () { ctl.abort(); }, 12000);
      post(body, ctl.signal).then(function (d) {
        clearTimeout(t); sending = false; next.disabled = false; offline.hidden = true;
        if (d.error) message(d.error); else if (d.done) finish(d); else show(d.question);
      }).catch(function () {
        clearTimeout(t); offline.textContent = 'انقطع الاتصال. لا تغلق الصفحة، نعيد المحاولة…'; offline.hidden = false; setTimeout(attempt, 2000);
      });
    })();
  }
  function save() {
    if (sending) return;
    if (pv) { label(); return; }
    if (draft) draft.abort();
    draft = new AbortController();
    post({question: q.id, value: value, final: false}, draft.signal).catch(function () {});
    label();
  }
  function answered() { return Array.isArray(value) ? value.some(function (v) { return v !== null; }) : value !== null; }
  function label() {
    var last = q.number === q.count;
    next.className = 'go' + (answered() ? '' : ' quiet');
    next.textContent = answered() ? (last ? 'إنهاء الاختبار' : 'السؤال التالي') : 'تخطي السؤال';
    delete next.dataset.sure;
  }
  next.addEventListener('click', function () {
    var partial = Array.isArray(value) && value.indexOf(null) > -1;
    if ((!answered() || partial) && !next.dataset.sure) {
      next.dataset.sure = 1; next.className = 'go sure';
      next.textContent = answered() ? 'لم تكمل التوصيل. اضغط مرة أخرى للمتابعة' : 'ستأخذ صفراً. اضغط مرة أخرى للتخطي'; return;
    }
    send({question: q.id, value: value, final: true});
  });

  function tick() {
    var left = Math.max(0, endsAt - performance.now()), s = Math.ceil(left / 1000);
    root.querySelector('[data-clock]').textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
    bar.querySelector('.time i').style.transform = 'scaleX(' + Math.min(1, left / 1000 / q.seconds) + ')';
    bar.classList.toggle('hurry', s <= Math.min(10, q.seconds / 3));
    if (!left) send({question: q.id, value: value, final: true});
  }

  function radios(wrap, buttons, pick) {
    wrap.setAttribute('role', 'radiogroup');
    function paint() { buttons.forEach(function (b, i) { b.setAttribute('aria-checked', value === i); }); if (pick) pick(); }
    buttons.forEach(function (b, i) { b.type = 'button'; b.setAttribute('role', 'radio'); b.addEventListener('click', function () { value = i; paint(); save(); }); wrap.appendChild(b); });
    paint(); return wrap;
  }
  var draw = {
    choice: function () {
      return [el('h1', 'ask', q.text), radios(el('div', 'opts'), q.options.map(function (o, i) {
        var b = el('button', 'opt'), l = el('span', 'ltr', LETTERS[i]); l.appendChild(svg('M33 7C20 1 5 11 5 26c0 13 11 20 22 19 12-1 19-11 18-22C44 11 34 4 22 7')); b.append(l, el('span', '', o)); return b;
      }))];
    },
    truefalse: function () {
      return [el('h1', 'ask', q.text), radios(el('div', 'tf'), [['y', 'M10 26l11 11 20-24'], ['n', 'M13 13l24 24M37 13L13 37']].map(function (p, i) {
        var b = el('button', p[0]); b.append(svg(p[1]), q.options[i]); return b;
      }))];
    },
    term: function () {
      var card = el('div', 'phrase'), slot = el('div', 'slot');
      card.append(el('h1', 'ask', q.text), slot);
      return [card, radios(el('div', 'chips'), q.options.map(function (o) { return el('button', '', o); }), function () {
        slot.textContent = value === null ? '' : q.options[value]; slot.classList.toggle('on', value !== null);
      })];
    },
    match: function () {
      var n = q.left_items.length, active = null;
      if (!Array.isArray(value)) value = Array(n).fill(null);
      var wrap = el('div', 'match'), r = el('div', 'col r'), l = el('div', 'col l');
      function make(col, text, click) { var b = el('button', '', text); b.type = 'button'; b.addEventListener('click', click); col.appendChild(b); return b; }
      function firstFree() { var i = value.indexOf(null); return i < 0 ? null : i; }
      function color(b, i) { if (i < 0) { b.removeAttribute('data-c'); b.style.cssText = ''; } else { b.dataset.c = i + 1; b.style.setProperty('--c', COLORS[i]); b.style.setProperty('--c1', COLORS[i] + '1F'); } }
      var firsts = q.left_items.map(function (t, i) { return make(r, t, function () {
        if (value[i] !== null) { value[i] = null; save(); } active = i; paint(); }); });
      var seconds = q.right_items.map(function (t, j) { return make(l, t, function () {
        var old = value.indexOf(j);
        if (old > -1) { value[old] = null; active = old; }
        else if (active !== null) { value[active] = j; active = firstFree(); }
        save(); paint(); }); });
      function paint() {
        firsts.forEach(function (b, i) { color(b, value[i] === null ? -1 : i); b.classList.toggle('on', active === i); b.setAttribute('aria-pressed', active === i); });
        seconds.forEach(function (b, j) { color(b, value.indexOf(j)); });
      }
      active = firstFree(); paint(); wrap.append(r, l);
      return (q.text ? [el('h1', 'ask', q.text)] : []).concat(wrap);
    }
  };

  function show(question) {
    q = question; value = q.value; endsAt = performance.now() + q.left * 1000;
    document.getElementById('intro').hidden = true; bar.hidden = foot.hidden = stage.hidden = false;
    root.querySelector('[data-n]').textContent = 'السؤال ' + q.number + ' من ' + q.count;
    root.querySelector('[data-p]').textContent = 'العلامة: ' + q.points;
    stage.replaceChildren.apply(stage, [el('p', 'kind', KINDS[q.kind])].concat(draw[q.kind]()));
    if (paused) paused = q.left * 1000;
    label(); scrollTo(0, 0); tick(); clearInterval(ticker); if (!paused) ticker = setInterval(tick, 200);
    if (pv) previewAt(q.number - 1);
  }
  function closing(nodes) {
    clearInterval(ticker); q = null; if (pv) previewAt(-1); document.getElementById('intro').hidden = true; bar.hidden = foot.hidden = true; stage.hidden = false;
    var card = el('div', 'card done'), home = el('a', 'go', 'العودة إلى الاختبارات'); home.href = root.dataset.home;
    card.append.apply(card, nodes.concat(home)); stage.replaceChildren(card); scrollTo(0, 0);
  }
  function finish(d) {
    var meter = el('div', 'meter'), fill = el('i'); fill.style.width = d.percent + '%'; meter.appendChild(fill);
    closing([el('h1', '', d.percent >= 50 ? 'أحسنت، أنهيت الاختبار' : 'أنهيت الاختبار'), el('p', 'mark', d.score), el('p', 'of', 'من ' + d.total), meter]);
  }
  function message(text) { closing([el('h1', '', text), el('p', 'of', '')]); }

  function previewAt(at) {
    var edit = document.getElementById('pvEdit');
    pv.querySelectorAll('[data-goto]').forEach(function (b, i) { b.toggleAttribute('aria-current', i === at); });
    document.getElementById('pvPause').hidden = at < 0;
    edit.textContent = at < 0 ? 'تعديل' : 'تعديل السؤال ' + (at + 1);
    edit.href = edit.href.split('#')[0] + (at < 0 ? '' : '#q' + (at + 1));
  }
  if (pv) {
    pv.addEventListener('click', function (e) {
      var b = e.target.closest('[data-goto]');
      if (b) { send({goto: Number(b.dataset.goto)}); return; }
      if (e.target.id !== 'pvPause' || !q || sending) return;
      if (paused) { endsAt = performance.now() + paused; paused = false; ticker = setInterval(tick, 200); }
      else { clearInterval(ticker); paused = Math.max(1, endsAt - performance.now()); }
      e.target.textContent = paused ? 'تشغيل الوقت' : 'إيقاف الوقت';
    });
  }

  document.getElementById('start').addEventListener('click', function () { this.disabled = true; send({}); });
  document.addEventListener('visibilitychange', function () { if (!document.hidden && q && !sending && !paused) tick(); });
})();
