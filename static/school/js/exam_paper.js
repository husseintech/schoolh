/* One renderer for both the live preview and the print page. */
(function (root) {
  'use strict';
  const LETTERS = ['أ', 'ب', 'ج', 'د', 'هـ', 'و'];
  const NO_NUMBER = ['عنوان قسم', 'تعليمات'];
  function node(tag, cls, text) { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function escapeHtml(t) { const d = document.createElement('div'); d.textContent = t || ''; return d.innerHTML.replace(/\n/g, '<br>'); }
  function questionHtml(q) { return q.html !== undefined && q.html !== null ? q.html : (q.text ? '<p>' + escapeHtml(q.text) + '</p>' : ''); }
  /* Strip anything active before inserting HTML (the server sanitises too; this covers local drafts and pasted text). */
  function safeFragment(html) {
    const doc = new DOMParser().parseFromString('<body>' + (html || '') + '</body>', 'text/html');
    doc.querySelectorAll('script,iframe,object,embed,link,meta,style,form,svg,math,base').forEach(x => x.remove());
    doc.querySelectorAll('*').forEach(x => Array.from(x.attributes).forEach(a => {
      if (/^on/i.test(a.name) || ((a.name === 'href' || a.name === 'src') && /^\s*(javascript|vbscript):/i.test(a.value))) x.removeAttribute(a.name);
    }));
    const frag = document.createDocumentFragment();
    Array.from(doc.body.childNodes).forEach(c => frag.append(document.importNode(c, true)));
    return frag;
  }
  function seeded(seed) { return function () { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; }; }
  function shuffle(list, rand) { const a = list.slice(); for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(rand() * (i + 1)); const t = a[i]; a[i] = a[j]; a[j] = t; } if (a.length > 1 && a.every((v, i) => v === list[i])) a.push(a.shift()); return a; }
  /* Models B/C/D: reorder questions inside each section and shuffle options; numbers stay in place. */
  function variant(questions, model) {
    if (!model || model === 'أ') return questions;
    const rand = seeded(1000 + model.charCodeAt(0) * 7);
    const out = []; let block = [];
    function flush() {
      const numbers = block.map(q => q.number), breaks = block.map(q => q.page_break);
      shuffle(block, rand).forEach((q, i) => {
        const c = Object.assign({}, q, { number: numbers[i], display_number: numbers[i], page_break: breaks[i] });
        if (c.type === 'اختيار من متعدد') { const filled = (c.choices || []).filter(x => String(x).trim()); if (filled.length) c.choices = shuffle(filled, rand); }
        if (c.type === 'توصيل') c.right = shuffle(String(c.right || '').split('\n').filter(x => x.trim()), rand).join('\n');
        out.push(c);
      });
      block = [];
    }
    questions.forEach(q => { if (NO_NUMBER.includes(q.type)) { flush(); out.push(q); } else block.push(q); });
    flush(); return out;
  }
  function draggable(wrap, handle, im, body, changed) {
    function track(e, move) {
      e.preventDefault();
      const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); changed(); };
      window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
    }
    wrap.addEventListener('pointerdown', e => {
      if (e.target === handle) return;
      const sx = e.clientX, sy = e.clientY, ox = Number(im.x || 0), oy = Number(im.y || 0), z = wrap.getBoundingClientRect().width / (wrap.offsetWidth || 1) || 1;
      track(e, ev => { im.x = Math.round(ox + (ev.clientX - sx) / z); im.y = Math.round(oy + (ev.clientY - sy) / z); wrap.style.transform = 'translate(' + im.x + 'px,' + im.y + 'px)'; });
    });
    handle.addEventListener('pointerdown', e => {
      e.stopPropagation();
      const sx = e.clientX, sw = wrap.getBoundingClientRect().width, full = body.getBoundingClientRect().width;
      const sign = getComputedStyle(body).direction === 'rtl' ? -1 : 1;
      track(e, ev => { im.width = Math.round(Math.max(10, Math.min(90, (sw + sign * (ev.clientX - sx)) / full * 100))); wrap.style.width = im.width + '%'; });
    });
  }
  function renderQuestion(q, options) {
    if (q.type === 'عنوان قسم' || q.type === 'تعليمات') {
      const s = node('section', 'xp-block ' + (q.type === 'عنوان قسم' ? 'xp-section' : 'xp-note') + (q.page_break ? ' xp-break' : ''));
      s.append(safeFragment(questionHtml(q))); return s;
    }
    const item = node('section', 'xp-question' + (q.page_break ? ' xp-break' : ''));
    const body = node('div', 'xp-body'), stem = node('div', 'xp-stem');
    stem.append(node('strong', 'xp-number', (q.number || q.display_number || '……') + '.'));
    const text = node('div', 'xp-text'); const html = questionHtml(q);
    if (html) text.append(safeFragment(html)); else text.textContent = '........................';
    stem.append(text); body.append(stem);
    const images = q.images && q.images.length ? q.images : (q.image ? [{ src: q.image, width: q.imageWidth || 40, x: 0, y: 0 }] : []);
    images.forEach((im, i) => {
      if (!/^data:image\//.test(im.src || '')) return;
      const wrap = node('span', 'xp-image'), img = node('img');
      img.src = im.src; img.alt = 'صورة السؤال ' + (i + 1); img.draggable = false;
      wrap.style.width = (im.width || 40) + '%'; wrap.style.transform = 'translate(' + Number(im.x || 0) + 'px,' + Number(im.y || 0) + 'px)';
      wrap.append(img);
      if (options.editable) { wrap.classList.add('xp-movable'); const h = node('span', 'xp-handle', '⤡'); wrap.append(h); draggable(wrap, h, im, body, options.changed); }
      body.append(wrap);
    });
    if (Array.isArray(q.table) && q.table.length) {
      const t = node('table', 'xp-table'), tb = node('tbody');
      q.table.forEach(cells => { const tr = node('tr'); cells.forEach(c => tr.append(node('td', '', c || ' '))); tb.append(tr); });
      t.append(tb); body.append(t);
    }
    if (q.type === 'اختيار من متعدد') {
      const grid = node('div', 'xp-choices'); let list = (q.choices || []).slice(0, 6);
      while (list.length && !String(list[list.length - 1]).trim() && list.length > 4) list.pop();
      if (!list.length) list = ['', '', '', ''];
      list.forEach((c, j) => { const d = node('div'); d.append(node('b', '', LETTERS[j] + ') '), richInline(c || '..............')); grid.append(d); });
      body.append(grid);
    }
    if (q.type === 'صح وخطأ') {
      const list = node('div', 'xp-tf');
      String(q.left || '').split('\n').filter(x => x.trim()).forEach((line, j) => { const d = node('div'); d.append(node('span', '', (j + 1) + ') '), richInline(line), node('span', 'xp-tf-box', '(        )')); list.append(d); });
      body.append(list);
    }
    if (q.type === 'توصيل') {
      const m = node('div', 'xp-match'), a = String(q.left || '').split('\n'), b = String(q.right || '').split('\n');
      [a, b].forEach(col => { const d = node('div'); (col.join('').trim() ? col : ['..............', '..............', '..............']).forEach(line => { const r = node('div'); r.append(richInline(line || ' ')); d.append(r); }); m.append(d); });
      body.append(m);
    }
    if (q.type === 'مقالي') { const lines = node('div', 'xp-lines'); for (let j = 0; j < Math.max(1, Math.min(20, Number(q.lines) || 3)); j++) lines.append(node('div')); body.append(lines); }
    item.append(body, node('div', 'xp-marks', '(' + (Number(q.marks) || 0) + ' علامات)'));
    return item;
  }
  /* Plain fields (choices, matching) may contain formulas written between $ signs. */
  function richInline(text) {
    const span = node('span');
    String(text).split(/(\$[^$]+\$)/).forEach(part => {
      if (/^\$[^$]+\$$/.test(part)) { const m = node('span', 'exam-math'); const src = part.slice(1, -1); m.setAttribute('data-math', src); m.setAttribute('data-mdir', /[A-Za-z]/.test(src.replace(/\\[A-Za-z]+/g, '')) ? 'ltr' : 'rtl'); if (m.getAttribute('data-mdir') === 'ltr') m.setAttribute('data-digits', 'en'); span.append(m); }
      else if (part) span.append(document.createTextNode(part));
    });
    return span;
  }
  function header(d) {
    const h = d.header, head = node('header', 'xp-header');
    const right = node('div', 'xp-header-right'), logo = node('div', 'xp-logo'), left = node('div', 'xp-header-left');
    ['دولة فلسطين', 'وزارة التربية والتعليم العالي', 'مديرية التربية والتعليم - يطا'].forEach(t => left.append(node('div', '', t)));
    left.append(node('strong', '', d.school || 'اسم المدرسة'));
    if (d.logo) { const img = node('img'); img.src = d.logo; img.alt = 'الشعار'; logo.append(img); }
    [['المبحث', d.subject || '—'], ['المدة', (d.duration || '—') + ' دقيقة'], ['اسم الاختبار', d.title || '—'], ['الصف', d.classes || '.............']].forEach(p => right.append(node('div', '', p[0] + ': ' + p[1])));
    head.append(left, logo, right);
    Object.assign(head.style, { fontSize: h.size + 'pt', fontWeight: h.weight, fontFamily: '"' + h.family + '", Arial, sans-serif', textAlign: h.align, lineHeight: h.line, letterSpacing: h.letter + 'px', padding: h.padding + 'px' });
    left.style.left = h.left + 'px'; right.style.left = h.right + 'px';
    return head;
  }
  function answerSheet(d, questions) {
    const wrap = node('div', 'xp-answers'); wrap.append(node('h3', '', 'ورقة الإجابة'));
    const table = node('table', 'xp-table'), body = node('tbody'), head = node('tr');
    head.append(node('th', '', 'السؤال'), node('th', '', 'الإجابة')); body.append(head);
    questions.filter(q => !NO_NUMBER.includes(q.type)).forEach(q => {
      if (q.type === 'صح وخطأ') {
        String(q.left || '').split('\n').filter(x => x.trim()).forEach((x, j) => { const tr = node('tr'); tr.append(node('td', '', q.number + ' / ' + (j + 1)), node('td', 'xp-bubbles', 'صح ◯        خطأ ◯')); body.append(tr); });
        return;
      }
      const tr = node('tr'), cell = node('td');
      if (q.type === 'اختيار من متعدد') { const n = Math.max(2, (q.choices || []).filter(x => String(x).trim()).length || 4); cell.className = 'xp-bubbles'; cell.textContent = LETTERS.slice(0, n).map(l => l + ' ◯').join('      '); }
      else { for (let j = 0; j < (q.type === 'مقالي' ? Math.min(6, Number(q.lines) || 3) : 2); j++) cell.append(node('div', 'xp-answer-line')); }
      tr.append(node('td', '', q.number || ''), cell); body.append(tr);
    });
    table.append(body); wrap.append(table); return wrap;
  }
  function render(container, data, options) {
    options = options || {};
    const model = options.model || '', questions = variant(data.questions || [], model);
    container.replaceChildren(); container.classList.add('xp-paper'); container.dir = 'rtl';
    container.style.fontFamily = '"' + (data.font || 'Traditional Arabic') + '", Arial, sans-serif';
    container.style.fontSize = (data.fontSize || 16) + 'pt';
    container.style.lineHeight = data.spacing || 1.45;
    container.append(header(data), node('hr', 'xp-rule'));
    const student = node('div', 'xp-student'); student.append(node('span', '', 'الاسم: ....................................................'));
    if (model) student.append(node('b', '', 'نموذج (' + model + ')'));
    container.append(student);
    if (options.answers) container.append(answerSheet(data, questions));
    else {
      const area = node('div', 'xp-area'); area.dir = data.direction === 'ltr' ? 'ltr' : 'rtl';
      questions.forEach(q => area.append(renderQuestion(q, options)));
      container.append(area, node('hr', 'xp-rule'), node('div', 'xp-end', 'كل التوفيق لكم'));
      const sign = node('div', 'xp-sign'); sign.append(node('div', '', 'معلم المادة'), node('strong', '', data.teacher || '')); container.append(sign);
    }
    root.ExamMath.hydrate(container);
  }
  root.ExamPaperView = { render: render, safeFragment: safeFragment, questionHtml: questionHtml, NO_NUMBER: NO_NUMBER, LETTERS: LETTERS };
})(window);
