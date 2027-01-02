(function () {
  var form = document.getElementById('oeForm'), box = document.getElementById('oeQuestions');
  var locked = !!form.dataset.locked, serial = 0, dirty = false;
  var NAMES = {choice: 'ضع دائرة', truefalse: 'صح أو خطأ', match: 'توصيل', term: 'اختيار المصطلح'};
  var err = form.querySelector('.oe-err');
  var $ = function (id) { return document.getElementById(id); };

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; }
  function input(value, hint, off) { var n = el('input', 'form-control'); n.value = value || ''; n.placeholder = hint; n.setAttribute('aria-label', hint); n.maxLength = 300; n.disabled = !!off; return n; }
  function iconBtn(icon, name, cls) { var b = el('button', cls); b.type = 'button'; b.setAttribute('aria-label', name); b.title = name; b.appendChild(el('i', 'bi ' + icon)); return b; }

  function optionRow(card, text, right) {
    var row = el('div', 'oe-row'), pick = el('label', 'oe-right'), radio = el('input');
    radio.type = 'radio'; radio.name = card.dataset.group; radio.checked = !!right; radio.setAttribute('aria-label', 'الإجابة الصحيحة');
    pick.title = 'الإجابة الصحيحة'; pick.appendChild(radio);
    row.append(pick, input(text, 'خيار', locked));
    if (!locked) row.appendChild(iconBtn('bi-x-lg', 'حذف الخيار', 'x'));
    return row;
  }
  function pairRow(pair) {
    var row = el('div', 'oe-row');
    row.append(input(pair[0], 'العمود الأول', locked), el('i', 'bi bi-arrow-left'), input(pair[1], 'ما يقابله', locked));
    if (!locked) row.appendChild(iconBtn('bi-x-lg', 'حذف الزوج', 'x'));
    return row;
  }
  function mark(card) { card.querySelectorAll('.oe-row').forEach(function (r) { var c = r.querySelector('input[type=radio]'); if (c) r.classList.toggle('is-right', c.checked); }); }

  function add(q) {
    var card = el('article', 'oe-q'), head = el('div', 'oe-q-head'), body = el('div', 'oe-q-body');
    card.dataset.kind = q.kind; card.dataset.group = 'right' + (++serial); if (q.id) card.dataset.id = q.id;
    head.append(el('span', 'oe-no'), el('b', '', NAMES[q.kind]));
    if (!locked) head.append(iconBtn('bi-chevron-up', 'تقديم السؤال', 'up'), iconBtn('bi-chevron-down', 'تأخير السؤال', 'down'), iconBtn('bi-trash', 'حذف السؤال', 'del'));
    var text = el('textarea', 'form-control text'); text.rows = 2; text.maxLength = 3000; text.value = q.text || ''; text.disabled = locked;
    text.placeholder = q.kind === 'term' ? 'العبارة أو التعريف الذي يختار الطالب مصطلحه' : q.kind === 'match' ? 'نص السؤال (اختياري)، مثال: صل كل عاصمة بدولتها' : 'نص السؤال';
    text.setAttribute('aria-label', text.placeholder);
    body.appendChild(text);

    var options = q.options && q.options.length ? q.options : null;
    if (q.kind === 'truefalse') {
      var tf = el('div', 'oe-tf');
      ['صح', 'خطأ'].forEach(function (name, i) {
        var l = el('label'), r = el('input'); r.type = 'radio'; r.name = card.dataset.group; r.value = i; r.checked = q.correct === i;
        l.append(r, el('span', '', name)); tf.appendChild(l);
      });
      body.append(el('p', 'oe-hint', 'حدد الإجابة الصحيحة:'), tf);
    } else {
      var rows = el('div', 'oe-rows');
      if (q.kind === 'match') {
        body.appendChild(el('p', 'oe-hint', 'اكتب كل زوج في سطر واحد كما يجب أن يُوصل. يُخلط الترتيب للطالب تلقائياً.'));
        (options || [['', ''], ['', ''], ['', '']]).forEach(function (p) { rows.appendChild(pairRow(p)); });
      } else {
        body.appendChild(el('p', 'oe-hint', q.kind === 'term' ? 'اكتب المصطلحات وحدد الدائرة بجانب المصطلح الصحيح.' : 'اكتب الخيارات وحدد الدائرة بجانب الإجابة الصحيحة.'));
        (options || ['', '', '', '']).forEach(function (o, i) { rows.appendChild(optionRow(card, o, q.correct === i)); });
      }
      body.appendChild(rows);
      if (!locked) { var more = el('button', 'oe-more', q.kind === 'match' ? '+ زوج آخر' : q.kind === 'term' ? '+ مصطلح آخر' : '+ خيار آخر'); more.type = 'button'; body.appendChild(more); }
    }
    var set = el('div', 'oe-set');
    function small(name, cls, value, off) {
      var l = el('label', '', name), n = el('input', 'form-control ' + cls);
      n.type = 'number'; n.min = 0; n.step = cls === 'pts' ? '0.25' : '1'; n.inputMode = cls === 'pts' ? 'decimal' : 'numeric'; n.value = value; n.disabled = !!off; l.appendChild(n); return l;
    }
    var secs = Number(q.seconds) || 60;
    set.append(small('العلامة', 'pts', q.points || 1), small('وقت السؤال: دقيقة', 'min', Math.floor(secs / 60), locked), small('ثانية', 'sec', secs % 60, locked));
    body.appendChild(set);
    card.append(head, body); box.appendChild(card); mark(card);
    return card;
  }

  function seconds(card) { return (Number(card.querySelector('.min').value) || 0) * 60 + (Number(card.querySelector('.sec').value) || 0); }
  function read(card) {
    var kind = card.dataset.kind, q = {id: card.dataset.id, kind: kind, text: card.querySelector('.text').value, points: card.querySelector('.pts').value, seconds: seconds(card), correct: null};
    if (kind === 'match') q.options = [].map.call(card.querySelectorAll('.oe-row'), function (r) { return [].map.call(r.querySelectorAll('.form-control'), function (i) { return i.value; }); });
    else {
      var radios = [].slice.call(card.querySelectorAll('input[type=radio]')), at = radios.findIndex(function (r) { return r.checked; });
      q.correct = at < 0 ? null : at;
      q.options = kind === 'truefalse' ? [] : [].map.call(card.querySelectorAll('.oe-row .form-control'), function (i) { return i.value; });
    }
    return q;
  }
  function cards() { return [].slice.call(box.children); }
  function refresh() {
    var all = cards(), points = 0, time = 0;
    all.forEach(function (c, i) {
      c.querySelector('.oe-no').textContent = i + 1; points += Number(c.querySelector('.pts').value) || 0; time += seconds(c);
      if (!locked) { c.querySelector('.up').disabled = i === 0; c.querySelector('.down').disabled = i === all.length - 1; }
    });
    form.querySelector('[data-sum=n]').textContent = all.length;
    form.querySelector('[data-sum=p]').textContent = Math.round(points * 100) / 100;
    var m = Math.floor(time / 60), s = time % 60;
    form.querySelector('[data-sum=t]').textContent = (m ? m + ' د' : '') + (m && s ? ' و' : '') + (s || !m ? s + ' ث' : '');
  }

  form.addEventListener('submit', function (e) { e.preventDefault(); });
  form.addEventListener('input', function (e) { dirty = true; err.hidden = true; var c = e.target.closest('.oe-q'); if (c) { c.classList.remove('bad'); mark(c); } refresh(); });
  box.addEventListener('click', function (e) {
    var b = e.target.closest('button'); if (!b) return;
    var card = b.closest('.oe-q'), rows = card.querySelector('.oe-rows');
    dirty = true;
    if (b.classList.contains('up')) card.previousElementSibling.before(card);
    else if (b.classList.contains('down')) card.nextElementSibling.after(card);
    else if (b.classList.contains('x')) { if (rows.children.length > 2) b.closest('.oe-row').remove(); }
    else if (b.classList.contains('oe-more')) {
      if (rows.children.length >= 10) return;
      var row = card.dataset.kind === 'match' ? pairRow(['', '']) : optionRow(card, '', false);
      rows.appendChild(row); row.querySelector('.form-control').focus();
    } else if (b.classList.contains('del')) {
      if (b.dataset.sure) card.remove();
      else { b.dataset.sure = 1; b.textContent = 'حذف؟'; b.style.width = 'auto'; setTimeout(function () { if (b.isConnected) { delete b.dataset.sure; b.style.width = ''; b.replaceChildren(el('i', 'bi bi-trash')); } }, 3000); }
    }
    refresh();
  });
  form.querySelectorAll('[data-add]').forEach(function (b) {
    b.addEventListener('click', function () {
      var last = box.lastElementChild;      // السؤال الجديد يأخذ وقت السابق وعلامته
      var card = add({kind: b.dataset.add, points: last ? last.querySelector('.pts').value : 1, seconds: last ? seconds(last) : 60});
      dirty = true; refresh(); card.scrollIntoView({block: 'center'}); card.querySelector('.text').focus({preventScroll: true});
    });
  });
  $('oeOpen').addEventListener('change', function () {
    if ($('oeClose').value || !this.value) return;
    var p = this.value.split(':'), t = Math.min(p[0] * 60 + Number(p[1]) + 30, 1439);
    $('oeClose').value = String(Math.floor(t / 60)).padStart(2, '0') + ':' + String(t % 60).padStart(2, '0');
  });

  function fail(text, index) {
    err.textContent = text; err.hidden = false;
    var card = index == null ? null : cards()[index];
    if (card) { card.classList.add('bad'); card.scrollIntoView({block: 'center'}); }
  }
  form.querySelectorAll('[data-save]').forEach(function (button) {
    button.addEventListener('click', function () {
      var buttons = form.querySelectorAll('[data-save]'), preview = button.dataset.save === 'preview';
      if (preview && !dirty && /\/edit\/$/.test(location.pathname)) { location.href = location.pathname.replace(/edit\/$/, 'preview/'); return; }
      if (preview && (button.dataset.live || locked)) { fail('الامتحان منشور. اضغط «حفظ التعديلات» أولاً ثم افتح المعاينة لترى ما غيّرته.'); return; }
      err.hidden = true; cards().forEach(function (c) { c.classList.remove('bad'); });
      buttons.forEach(function (b) { b.disabled = true; });
      fetch(location.pathname, {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRFToken': form.querySelector('[name=csrfmiddlewaretoken]').value},
        body: JSON.stringify({
          publish: button.dataset.save === 'publish', preview: preview, title: $('oeTitle').value, subject: $('oeSubject').value, teacher: $('oeTeacher') ? $('oeTeacher').value : null,
          classes: [].map.call(form.querySelectorAll('[name=classes]:checked'), function (c) { return c.value; }),
          date: $('oeDate').value, open_time: $('oeOpen').value, close_time: $('oeClose').value, instructions: $('oeInfo').value, questions: cards().map(read)
        })}).then(function (r) { return r.json(); }).then(function (d) {
        if (d.ok) { dirty = false; location.href = d.url; return; }
        fail(d.error, d.question); buttons.forEach(function (b) { b.disabled = false; });
      }).catch(function () {
        fail('لم يُحفظ الامتحان. تأكد من الإنترنت ثم اضغط الحفظ مرة أخرى؛ ما كتبته باقٍ في الصفحة.');
        buttons.forEach(function (b) { b.disabled = false; });
      });
    });
  });
  addEventListener('beforeunload', function (e) { if (dirty) e.preventDefault(); });
  JSON.parse($('oeData').textContent).forEach(add);
  refresh();
  var at = /^#q(\d+)$/.exec(location.hash), target = at && cards()[at[1] - 1];      // قادم من «تعديل السؤال» في المعاينة
  if (target) setTimeout(function () { target.scrollIntoView({block: 'center'}); target.classList.add('here'); }, 150);
})();
