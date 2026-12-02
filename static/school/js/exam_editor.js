(function () {
  'use strict';
  const form = document.getElementById('exam-form');
  if (form) form.noValidate = true;
  const list = document.querySelectorAll('.delete-paper');
  /* two-click delete (works where browser confirm dialogs are suppressed) */
  function twoClick(button, action) {
    let timer;
    button.addEventListener('click', e => {
      if (button.classList.contains('armed')) { clearTimeout(timer); button.classList.remove('armed'); button.textContent = button.dataset.label; if (action) { e.preventDefault(); action(); } return; }
      e.preventDefault(); button.dataset.label = button.textContent; button.textContent = 'اضغط للتأكيد'; button.classList.add('armed');
      timer = setTimeout(() => { button.classList.remove('armed'); button.textContent = button.dataset.label; }, 4000);
    });
  }
  list.forEach(f => twoClick(f.querySelector('button')));
  const search = document.getElementById('paper-search');
  if (search) search.addEventListener('input', () => document.querySelectorAll('.exam-list-row').forEach(r => { r.style.display = r.textContent.includes(search.value.trim()) ? '' : 'none'; }));
  if (!form) return;

  const cfg = JSON.parse(document.getElementById('editor-data').textContent);
  const $ = id => document.getElementById(id);
  const editorBox = $('question-editor');
  const NO_NUMBER = ExamPaperView.NO_NUMBER, LETTERS = ExamPaperView.LETTERS;
  let questions = (cfg.questions || []).map(normalise), deleted = [], dirty = false, saving = false, revision = 0, draftPending = null, activeEditor = null;

  function normalise(q) {
    const c = Object.assign({ type: 'مقالي', marks: '', lines: 3, number: '', choices: ['', '', '', ''], left: '', right: '' }, q);
    c.html = ExamPaperView.questionHtml(q);
    c.images = (c.images || []).slice();
    if (!c.images.length && c.image) { c.images.push({ src: c.image, width: c.imageWidth || 40, x: 0, y: 0 }); }
    delete c.image; delete c.imageWidth;
    if (!Array.isArray(c.table) || !c.table.length) delete c.table;
    return c;
  }
  function node(tag, cls, text) { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function button(text, cls, fn, title) { const b = node('button', 'btn btn-sm ' + cls, text); b.type = 'button'; if (title) { b.title = title; b.setAttribute('aria-label', title); } if (fn) b.addEventListener('click', fn); return b; }
  function field(label, value, change, kind) {
    const wrap = node('div', 'exam-field'), lab = node('label', '', label), el = node(kind === 'textarea' ? 'textarea' : 'input');
    if (kind === 'textarea') el.rows = 4; else el.type = kind || 'text';
    el.value = value === undefined || value === null ? '' : value;
    el.addEventListener('input', () => { change(el.value); changed(); });
    el.addEventListener('focus', () => { lastPlain = el; });
    lab.append(el); wrap.append(lab); return wrap;
  }
  let lastPlain = null;

  /* ------------------------------------------------------------ drafts (IndexedDB) */
  const draftKey = () => ['exam', cfg.user, cfg.teacherId, cfg.paperId || 'new'].join(':');
  function store(mode, fn) {
    return new Promise((resolve, reject) => {
      const open = indexedDB.open('schoolh-exams', 1);
      open.onupgradeneeded = () => open.result.createObjectStore('drafts');
      open.onerror = () => reject(open.error);
      open.onsuccess = () => { const db = open.result, tx = db.transaction('drafts', mode), r = fn(tx.objectStore('drafts')); tx.oncomplete = () => { db.close(); resolve(r.result); }; tx.onerror = () => { db.close(); reject(tx.error); }; };
    });
  }
  function snapshot() {
    const fields = {};
    new FormData(form).forEach((v, k) => { if (['csrfmiddlewaretoken', 'questions_json', 'class_ids', 'paper_id', 'teacher_id', 'font_file', 'font_display_name'].indexOf(k) < 0) fields[k] = v; });
    return { fields: fields, classes: Array.from(form.querySelectorAll('[name=class_ids]:checked')).map(x => x.value), questions: JSON.parse(JSON.stringify(questions)), at: Date.now() };
  }
  let draftTimer;
  function saveDraft() {
    clearTimeout(draftTimer);
    if (!dirty || draftPending) return Promise.resolve();
    return store('readwrite', s => s.put(snapshot(), draftKey())).then(() => { if (dirty) state('مسودة محفوظة على هذا الجهاز ' + new Date().toLocaleTimeString('ar')); }).catch(() => state('تعذر حفظ المسودة — احفظ الاختبار الآن'));
  }
  function state(text) { $('save-state').textContent = text; }
  function changed() {
    dirty = true; revision++;
    updateTotal();
    state('تغييرات غير محفوظة…');
    clearTimeout(draftTimer); draftTimer = setTimeout(saveDraft, 800);
  }
  window.addEventListener('beforeunload', e => { if (dirty) { saveDraft(); e.preventDefault(); e.returnValue = ''; } });
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') saveDraft(); });
  function applyDraft(d) {
    Object.keys(d.fields).forEach(k => { const el = form.elements[k]; if (el) el.value = d.fields[k]; });
    form.querySelectorAll('[name=class_ids]').forEach(x => { x.checked = d.classes.includes(x.value); });
    $('exam-direction-selector').value = $('exam-direction-value').value;
    syncHeaderControls();
    questions = d.questions.map(normalise); renderEditor(); changed();
  }
  store('readonly', s => s.get(draftKey())).then(d => {
    if (!d || (cfg.paperId && d.at / 1000 <= cfg.updated)) return;
    draftPending = d; $('draft-time').textContent = '(' + new Date(d.at).toLocaleString('ar') + ') — ' + d.questions.length + ' سؤال';
    $('draft-banner').classList.remove('d-none');
  }).catch(() => {});
  $('draft-restore').addEventListener('click', () => { const d = draftPending; draftPending = null; $('draft-banner').classList.add('d-none'); applyDraft(d); });
  twoClick($('draft-discard'), () => { draftPending = null; $('draft-banner').classList.add('d-none'); store('readwrite', s => s.delete(draftKey())).then(saveDraft).catch(() => {}); });

  /* ------------------------------------------------------------ images */
  function compress(file) {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file), img = new Image();
      img.onload = () => {
        let max = 1300, quality = .82, out = '';
        const keepAlpha = /png|gif|webp/.test(file.type);
        for (let i = 0; i < 6; i++) {
          const k = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight)), c = document.createElement('canvas');
          c.width = Math.max(1, Math.round(img.naturalWidth * k)); c.height = Math.max(1, Math.round(img.naturalHeight * k));
          const g = c.getContext('2d');
          const png = keepAlpha && i < 1;
          if (!png) { g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); }
          g.drawImage(img, 0, 0, c.width, c.height);
          out = png ? c.toDataURL('image/png') : c.toDataURL('image/jpeg', quality);
          if (out.length < 350000) break;
          if (!png) { max = Math.round(max * .8); quality = Math.max(.55, quality - .08); }
        }
        URL.revokeObjectURL(url); resolve(out);
      };
      img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('تعذر قراءة الصورة')); };
      img.src = url;
    });
  }

  /* ------------------------------------------------------------ rich editor */
  function mountEditor(target, q) {
    if (!window.tinymce) { target.contentEditable = 'true'; target.addEventListener('input', () => { q.html = target.innerHTML; changed(); }); return; }
    tinymce.init({
      target: target, inline: true, license_key: 'gpl', language: 'ar', directionality: $('exam-direction-selector').value,
      language_url: cfg.tinymce.replace(/tinymce[^/]*\.js.*$/, 'langs/ar.js'),
      base_url: cfg.tinymce.replace(/\/[^/]*$/, ''), suffix: '.min',
      fixed_toolbar_container: '#tiny-toolbar', menubar: false, promotion: false, branding: false, toolbar_mode: 'wrap',
      plugins: 'advlist lists table image charmap directionality searchreplace link nonbreaking',
      toolbar: 'undo redo | exammath examblank | bold italic underline strikethrough | fontsize forecolor backcolor | alignright aligncenter alignleft alignjustify | rtl ltr | bullist numlist outdent indent | table image charmap | superscript subscript | searchreplace removeformat',
      font_size_formats: '10pt 12pt 14pt 16pt 18pt 20pt 24pt 28pt', table_default_attributes: { border: '1' }, table_default_styles: { 'border-collapse': 'collapse', width: '100%' },
      convert_urls: false, paste_data_images: true, automatic_uploads: true, file_picker_types: 'image', object_resizing: true,
      images_upload_handler: info => compress(info.blob()),
      file_picker_callback: done => { const i = document.createElement('input'); i.type = 'file'; i.accept = 'image/*'; i.onchange = () => compress(i.files[0]).then(src => done(src, { alt: '', width: '300' })); i.click(); },
      extended_valid_elements: 'span[class|style|dir|data-math|data-mdir|data-digits|contenteditable]',
      content_css: false,
      setup: editor => {
        editor.ui.registry.addButton('exammath', { text: '∑ معادلة', tooltip: 'إدراج معادلة', onAction: () => openMath(editor, null) });
        editor.ui.registry.addButton('examblank', { text: 'فراغ', tooltip: 'إدراج فراغ للإجابة', onAction: () => editor.insertContent('&nbsp;........................&nbsp;') });
        editor.on('init', () => { editor.setContent(q.html || ''); ExamMath.hydrate(editor.getBody()); editor.undoManager.clear(); });
        editor.on('SetContent Undo Redo', () => ExamMath.hydrate(editor.getBody()));
        editor.on('focus', () => { activeEditor = editor; lastPlain = null; });
        editor.on('dblclick', e => { const m = e.target.closest && e.target.closest('[data-math]'); if (m) openMath(editor, m); });
        editor.on('input change undo redo ExecCommand ObjectResized', () => { if (!editor.initialized) return; const html = stored(editor.getContent()); if (html !== q.html) { q.html = html; changed(); } });
        q._editor = editor;
        Object.defineProperty(q, '_editor', { enumerable: false, writable: true, configurable: true });
      }
    });
  }
  /* formulas are saved as an empty-bodied span carrying their source */
  function stored(html) {
    const t = document.createElement('template'); t.innerHTML = html;
    t.content.querySelectorAll('span[data-math]').forEach(s => { s.textContent = '\u2063'; });
    return t.innerHTML;
  }
  function flushEditors() { questions.forEach(q => { if (q._editor && q._editor.initialized) q.html = stored(q._editor.getContent()); }); }
  function destroyEditors() { if (window.tinymce) { flushEditors(); tinymce.remove(); } activeEditor = null; $('tiny-toolbar').replaceChildren(); }

  /* ------------------------------------------------------------ math dialog */
  const KEYS = [['كسر', '\\كسر{|}{}'], ['جذر', '\\جذر{|}'], ['جذر نوني', '\\جذر[|]{}'], ['أسّ', '^{|}'], ['دليل', '_{|}'], ['نهاية', '\\نها_{س \\to |} '], ['تكامل', '\\تكامل_{|}^{} '], ['مجموع', '\\مجموع_{|}^{} '], ['( )', '\\قوس{|}'], ['| |', '\\مطلق{|}'], ['متجه', '\\متجه{|}'], ['قطعة', '\\قطعة{|}'], ['مصفوفة', '\\مصفوفة{| & \\\\  & }'], ['محددة', '\\محددة{| & \\\\  & }'], ['جا', '\\جا '], ['جتا', '\\جتا '], ['ظا', '\\ظا '], ['لو', '\\لو_{|} '],
    ['س', 'س '], ['ص', 'ص '], ['ع', 'ع '], ['+', '+'], ['−', '-'], ['×', '\\times '], ['÷', '\\div '], ['=', '='], ['≠', '\\ne '], ['<', '<'], ['>', '>'], ['≤', '\\le '], ['≥', '\\ge '], ['±', '\\pm '], ['≈', '\\approx '], ['π', '\\pi '], ['θ', '\\theta '], ['∞', '\\infty '], ['°', '\\degree '], ['∠', '\\angle '], ['△', '\\triangle '], ['⊥', '\\perp '], ['∥', '\\parallel '], ['∈', '\\in '], ['∉', '\\notin '], ['⊂', '\\subset '], ['∪', '\\cup '], ['∩', '\\cap '], ['∅', '\\empty '], ['←', '\\to '], ['∴', '\\therefore ']];
  const dialog = $('math-dialog'), source = $('math-source'), mode = $('math-mode');
  let mathTarget = null;
  const mathOptions = () => ({ dir: mode.value.split('-')[0], digits: mode.value.split('-')[1] });
  function mathPreview() { $('math-preview').replaceChildren(ExamMath.render(source.value, mathOptions())); }
  function insertKey(template) {
    const a = source.selectionStart, b = source.selectionEnd, selected = source.value.slice(a, b);
    const mark = template.indexOf('|') >= 0 && template.indexOf('\\مطلق{') !== 0 ? template.indexOf('|') : (template.indexOf('{') >= 0 ? template.indexOf('{') + 1 : -1);
    let text = template, cursor = template.length;
    if (template === '\\مطلق{|}') { text = '\\مطلق{' + selected + '}'; cursor = 6 + selected.length; }
    else if (mark >= 0 && template[mark] === '|') { text = template.slice(0, mark) + selected + template.slice(mark + 1); cursor = mark + selected.length; }
    source.setRangeText(text, a, b, 'end'); source.selectionStart = source.selectionEnd = a + cursor; source.focus(); mathPreview();
  }
  KEYS.forEach(k => { const b = node('button', '', k[0]); b.type = 'button'; b.addEventListener('click', () => insertKey(k[1])); $('math-keys').append(b); });
  source.addEventListener('input', mathPreview); mode.addEventListener('change', mathPreview);
  function openMath(editor, element) {
    mathTarget = { editor: editor, element: element, bookmark: editor.selection.getBookmark(2, true) };
    source.value = element ? element.getAttribute('data-math') : '';
    mode.value = element ? (element.getAttribute('data-mdir') || 'rtl') + '-' + (element.getAttribute('data-digits') || 'ar') : ($('exam-direction-selector').value === 'ltr' ? 'ltr-en' : 'rtl-ar');
    if (!mode.value) mode.value = 'rtl-ar';
    mathPreview(); dialog.showModal(); source.focus();
  }
  $('math-insert').addEventListener('click', () => {
    const t = mathTarget, o = mathOptions(), text = source.value.trim(); dialog.close();
    if (!t || !text) return;
    const span = document.createElement('span'); span.className = 'exam-math'; span.setAttribute('data-math', text); span.setAttribute('data-mdir', o.dir); span.setAttribute('data-digits', o.digits); span.setAttribute('contenteditable', 'false'); span.textContent = '\u2063';
    t.editor.focus();
    if (t.element) t.editor.selection.select(t.element); else t.editor.selection.moveToBookmark(t.bookmark);
    t.editor.undoManager.transact(() => t.editor.insertContent(span.outerHTML + '&nbsp;'));
    ExamMath.hydrate(t.editor.getBody()); t.editor.fire('change');
  });
  document.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', () => b.closest('dialog').close()));

  /* ------------------------------------------------------------ question cards */
  function nextNumber() { const n = questions.map(q => parseInt(q.number, 10)).filter(x => !isNaN(x)); return String(n.length ? Math.max.apply(null, n) + 1 : 1); }
  function updateTotal() { $('marks-total').textContent = questions.reduce((s, q) => s + (NO_NUMBER.includes(q.type) ? 0 : Number(q.marks) || 0), 0) + ' علامة'; $('question-count').textContent = questions.filter(q => !NO_NUMBER.includes(q.type)).length + ' سؤال'; $('undo-delete').disabled = !deleted.length; }
  function restructure(fn, focusIndex) { destroyEditors(); fn(); renderEditor(); changed(); if (focusIndex !== undefined && editorBox.children[focusIndex]) editorBox.children[focusIndex].scrollIntoView({ block: 'center' }); }
  function renderEditor() {
    if (window.tinymce) tinymce.remove();
    editorBox.replaceChildren();
    questions.forEach((q, i) => {
      const plain = NO_NUMBER.includes(q.type), card = node('div', 'exam-question'), head = node('div', 'exam-question-head'), tools = node('div', 'exam-actions');
      head.append(node('strong', '', plain ? q.type : 'السؤال ' + (q.number || '…') + ' · ' + q.type));
      const up = button('↑', 'btn-outline-secondary', () => restructure(() => { questions.splice(i - 1, 0, questions.splice(i, 1)[0]); }, i - 1), 'تحريك لأعلى'); up.disabled = i === 0;
      const down = button('↓', 'btn-outline-secondary', () => restructure(() => { questions.splice(i + 1, 0, questions.splice(i, 1)[0]); }, i + 1), 'تحريك لأسفل'); down.disabled = i === questions.length - 1;
      tools.append(up, down, button('تكرار', 'btn-outline-secondary', () => restructure(() => { const c = normalise(JSON.parse(JSON.stringify(q))); if (!plain) c.number = nextNumber(); questions.splice(i + 1, 0, c); }, i + 1)),
        button(q.page_break ? '✓ صفحة جديدة' : 'صفحة جديدة قبله', q.page_break ? 'btn-warning' : 'btn-outline-secondary', () => restructure(() => { q.page_break = !q.page_break; }, i)),
        button('حذف', 'btn-outline-danger', () => restructure(() => { deleted.push({ at: i, q: questions.splice(i, 1)[0] }); })));
      head.append(tools); card.append(head);
      if (!plain) {
        const row = node('div', 'exam-question-grid');
        row.append(field('رقم السؤال (إجباري)', q.number, v => { q.number = v; head.firstChild.textContent = 'السؤال ' + (v || '…') + ' · ' + q.type; }), field('العلامة', q.marks, v => { q.marks = v; updateTotal(); }, 'number'));
        if (q.type === 'مقالي') row.append(field('عدد أسطر الإجابة', q.lines || 3, v => { q.lines = Math.max(1, Math.min(20, parseInt(v, 10) || 1)); }, 'number'));
        card.append(row);
      }
      card.append(node('div', 'small text-secondary mb-1', plain ? 'النص:' : 'نص السؤال (اضغط داخله لتظهر أدوات التنسيق والمعادلات أعلى الصفحة):'));
      const rich = node('div', 'exam-rich'); rich.id = 'rich-' + i + '-' + Date.now(); rich.dir = $('exam-direction-selector').value; card.append(rich);
      if (q.type === 'اختيار من متعدد') {
        const grid = node('div', 'exam-question-grid'); q.choices = q.choices || [];
        while (q.choices.length < 4) q.choices.push('');
        q.choices.forEach((v, j) => grid.append(field('الخيار ' + LETTERS[j], v, x => { q.choices[j] = x; })));
        card.append(grid);
        if (q.choices.length < 6) card.append(button('+ خيار', 'btn-outline-secondary mb-2', () => restructure(() => q.choices.push(''), i)));
      }
      if (q.type === 'صح وخطأ') card.append(field('العبارات (كل عبارة بسطر)', q.left, v => { q.left = v; }, 'textarea'));
      if (q.type === 'توصيل') { const cols = node('div', 'exam-question-grid'); cols.append(field('العمود الأول (كل عنصر بسطر)', q.left, v => { q.left = v; }, 'textarea'), field('العمود الثاني (كل عنصر بسطر)', q.right, v => { q.right = v; }, 'textarea')); card.append(cols); }
      if (!plain) {
        if (['اختيار من متعدد', 'صح وخطأ', 'توصيل'].includes(q.type)) card.append(node('div', 'small text-secondary mb-2', 'لكتابة معادلة داخل هذه الخانات ضعها بين علامتي $ مثل: $س^2$'));
        const extras = node('div', 'exam-actions mb-2'), label = node('label', 'btn btn-sm btn-outline-primary mb-0', 'إدراج صور (قابلة للسحب)'), input = node('input'); input.type = 'file'; input.accept = 'image/*'; input.multiple = true; input.hidden = true; label.append(input);
        input.addEventListener('change', () => { const files = Array.from(input.files || []).slice(0, 10 - q.images.length); Promise.all(files.map(compress)).then(all => restructure(() => all.forEach(src => q.images.push({ src: src, width: 40, x: 0, y: 0 })), i)).catch(e => message(e.message, false)); });
        extras.append(label, button(q.table ? 'حذف الجدول' : 'إضافة جدول 3×3', 'btn-outline-secondary', () => restructure(() => { if (q.table) delete q.table; else q.table = [['', '', ''], ['', '', ''], ['', '', '']]; }, i)));
        card.append(extras);
        q.images.forEach((im, k) => { const row = node('div', 'exam-image-controls'), thumb = node('img', 'exam-thumb'), range = node('input'); thumb.src = /^data:image\//.test(im.src) ? im.src : ''; thumb.alt = ''; range.type = 'range'; range.min = 10; range.max = 90; range.value = im.width || 40; range.addEventListener('input', () => { im.width = Number(range.value); changed(); }); row.append(thumb, range, button('إعادة الموضع', 'btn-outline-secondary', () => { im.x = 0; im.y = 0; changed(); }), button('حذف', 'btn-outline-danger', () => restructure(() => q.images.splice(k, 1), i))); card.append(row); });
        if (q.table) {
          const table = node('table', 'exam-table-edit'), body = node('tbody');
          q.table.forEach((cells, r) => { const tr = node('tr'); cells.forEach((v, c) => { const td = node('td'), el = node('input'); el.value = v; el.setAttribute('aria-label', 'خلية ' + (r + 1) + '-' + (c + 1)); el.addEventListener('input', () => { q.table[r][c] = el.value; changed(); }); el.addEventListener('focus', () => { lastPlain = el; }); td.append(el); tr.append(td); }); body.append(tr); });
          table.append(body); const wrap = node('div'); wrap.style.overflowX = 'auto'; wrap.append(table);
          const t = node('div', 'exam-actions');
          t.append(button('+ صف', 'btn-outline-secondary', () => restructure(() => { if (q.table.length < 20) q.table.push(Array(q.table[0].length).fill('')); }, i)), button('+ عمود', 'btn-outline-secondary', () => restructure(() => { if (q.table[0].length < 10) q.table.forEach(r => r.push('')); }, i)), button('− صف', 'btn-outline-secondary', () => restructure(() => { if (q.table.length > 1) q.table.pop(); }, i)), button('− عمود', 'btn-outline-secondary', () => restructure(() => { if (q.table[0].length > 1) q.table.forEach(r => r.pop()); }, i)));
          card.append(wrap, t);
        }
      }
      editorBox.append(card); mountEditor(rich, q);
    });
    updateTotal();
  }

  /* ------------------------------------------------------------ preview, header, print */
  function collect() {
    flushEditors();
    const v = n => form.elements[n].value, sub = form.elements.subject_id;
    return {
      title: v('exam_name'), subject: sub.value ? sub.options[sub.selectedIndex].text : '', duration: v('duration'), teacher: cfg.teacher, school: cfg.school, logo: cfg.logo,
      classes: Array.from(form.querySelectorAll('[name=class_ids]:checked')).map(x => x.parentElement.textContent.trim()).join('، '),
      direction: $('exam-direction-selector').value, font: v('font_name'), fontSize: Number(v('font_size')),
      header: { size: v('header_font_size'), weight: v('header_font_weight'), family: v('header_font_family'), align: v('header_text_align'), line: v('header_line_height'), letter: v('header_letter_spacing'), padding: v('header_padding'), left: Number(v('header_left_offset')), right: Number(v('header_right_offset')) },
      questions: questions
    };
  }
  const previewBox = $('view-preview'), paper = $('paper-preview');
  function fit() { const w = previewBox.clientWidth; if (w) paper.parentElement && (paper.style.zoom = Math.min(1, (w - 12) / 794)); }
  function drawPreview() { ExamPaperView.render(paper, collect(), { editable: true, changed: () => { changed(); drawPreview(); } }); fit(); }
  function show(view) {
    document.querySelectorAll('[data-view]').forEach(b => b.classList.toggle('active', b.dataset.view === view));
    $('view-edit').classList.toggle('d-none', view !== 'edit'); previewBox.classList.toggle('d-none', view !== 'preview'); $('tiny-toolbar').classList.toggle('d-none', view !== 'edit');
    if (view === 'preview') drawPreview();
  }
  document.querySelectorAll('[data-view]').forEach(b => b.addEventListener('click', () => show(b.dataset.view)));
  window.addEventListener('resize', fit);
  $('print-now').addEventListener('click', () => { show('preview'); setTimeout(() => window.print(), 150); });
  window.addEventListener('beforeprint', () => { drawPreview(); paper.style.zoom = 1; });
  window.addEventListener('afterprint', fit);
  const HEADER = { 'preview-header-size': 'header-font-size-value', 'preview-header-weight': 'header-font-weight-value', 'preview-header-line': 'header-line-height-value', 'preview-header-letter': 'header-letter-spacing-value', 'preview-header-padding': 'header-padding-value', 'preview-header-left-offset': 'header-left-offset-value', 'preview-header-right-offset': 'header-right-offset-value', 'preview-header-family': 'header-font-family-value', 'preview-header-align': 'header-text-align-value' };
  function syncHeaderControls() { Object.keys(HEADER).forEach(id => { const el = $(id), v = $(HEADER[id]).value; el.value = v; if (el.tagName === 'SELECT' && el.value !== v) { el.add(new Option(v, v)); el.value = v; } }); }
  syncHeaderControls();
  Object.keys(HEADER).forEach(id => $(id).addEventListener('input', () => { $(HEADER[id]).value = $(id).value; changed(); show('preview'); }));
  $('exam-direction-selector').addEventListener('change', () => restructure(() => { $('exam-direction-value').value = $('exam-direction-selector').value; }));
  ['input', 'change'].forEach(type => $('exam-meta').addEventListener(type, e => { if (e.target.name && !e.target.name.startsWith('font_display') && e.target.type !== 'file') changed(); }));

  document.querySelectorAll('[data-add]').forEach(b => b.addEventListener('click', () => restructure(() => { const kind = b.dataset.add, plain = NO_NUMBER.includes(kind); questions.push(normalise({ type: kind, html: '', number: plain ? '' : nextNumber(), marks: '' })); }, questions.length)));
  twoClick($('clear-questions'), () => restructure(() => { questions.map((q, i) => ({ at: i, q: q })).reverse().forEach(x => deleted.push(x)); questions = []; }));
  $('undo-delete').addEventListener('click', () => restructure(() => { const d = deleted.pop(); if (d) questions.splice(Math.min(d.at, questions.length), 0, d.q); }));

  /* ------------------------------------------------------------ question bank */
  const bank = $('bank-dialog'); let bankItems = [];
  function bankUrl(extra) { return cfg.bankUrl + '?teacher_id=' + cfg.teacherId + (extra || ''); }
  function drawBank() {
    const term = $('bank-search').value.trim(), box = $('bank-list'); box.replaceChildren();
    const found = bankItems.filter(x => (x.text + ' ' + x.exam + ' ' + x.subject + ' ' + x.type).includes(term)).slice(0, 100);
    if (!found.length) box.textContent = 'لا توجد أسئلة مطابقة.';
    found.forEach(x => { const row = node('div', 'bank-row'), info = node('div'); info.append(node('div', 'fw-bold', x.text || '(' + x.type + ')'), node('div', 'small text-secondary', x.type + ' · ' + x.exam + ' · ' + x.subject));
      row.append(info, button('إضافة', 'btn-outline-primary', e => { const b = e.currentTarget; b.disabled = true; fetch(bankUrl('&paper=' + x.paper + '&index=' + x.index)).then(r => r.json()).then(d => { if (!d.ok) throw new Error(d.error); restructure(() => { const q = normalise(d.question); if (!NO_NUMBER.includes(q.type)) q.number = nextNumber(); questions.push(q); }); b.textContent = '✓ أضيف'; }).catch(() => { b.disabled = false; b.textContent = 'تعذر، أعد المحاولة'; }); })); box.append(row); });
  }
  $('open-bank').addEventListener('click', () => { bank.showModal(); $('bank-list').textContent = 'جارٍ التحميل…'; fetch(bankUrl()).then(r => r.json()).then(d => { bankItems = d.items || []; drawBank(); }).catch(() => { $('bank-list').textContent = 'تعذر تحميل الأسئلة.'; }); });
  $('bank-search').addEventListener('input', drawBank);

  /* ------------------------------------------------------------ save without leaving the page */
  function message(text, ok) { const m = $('save-message'); m.textContent = text; m.className = 'alert w-100 mb-0 py-2 ' + (ok ? 'alert-success' : 'alert-danger'); }
  form.addEventListener('submit', e => {
    e.preventDefault(); if (saving) return;
    flushEditors();
    const fail = text => { message(text, false); };
    if (!form.elements.exam_name.value.trim()) { $('exam-meta').open = true; return fail('اكتب اسم الاختبار.'); }
    if (!form.elements.subject_id.value) { $('exam-meta').open = true; return fail('اختر المبحث.'); }
    if (!form.querySelector('[name=class_ids]:checked')) { $('exam-meta').open = true; return fail('اختر صفًا أو شعبة واحدة على الأقل.'); }
    const duration = Number(form.elements.duration.value); if (!(duration >= 1 && duration <= 600)) { $('exam-meta').open = true; return fail('المدة يجب أن تكون بين 1 و600 دقيقة.'); }
    const missing = questions.findIndex(q => !NO_NUMBER.includes(q.type) && !String(q.number || '').trim());
    if (missing >= 0) return fail('أدخل رقم السؤال للعنصر رقم ' + (missing + 1) + ' قبل الحفظ.');
    if (questions.length > 100) return fail('الحد الأقصى 100 عنصر في الاختبار الواحد.');
    $('questions-json').value = JSON.stringify(questions);
    const body = new FormData(form); body.delete('font_file'); body.delete('font_display_name');
    let size = 0; body.forEach(v => { size += new Blob([v]).size; });
    if (size > 4200000) return fail('حجم الاختبار كبير بسبب الصور (' + (size / 1048576).toFixed(1) + ' م.ب). احذف بعض الصور أو قسّم الاختبار.');
    saving = true; $('save-button').disabled = true; state('جارٍ الحفظ…');
    const sent = revision, oldKey = draftKey();
    saveDraft();
    fetch(form.getAttribute('action') || location.pathname + location.search, { method: 'POST', body: body, headers: { 'X-Requested-With': 'XMLHttpRequest' }, credentials: 'same-origin' })
      .then(r => r.json().catch(() => { throw new Error(r.status === 403 || r.redirected ? 'انتهت الجلسة. سجّل الدخول في تبويب آخر ثم أعد تحميل هذه الصفحة واستعد المسودة.' : 'تعذر الحفظ (' + r.status + ').'); }))
      .then(d => {
        if (!d.ok) throw new Error(d.error);
        if (!cfg.paperId) { const h = node('input'); h.type = 'hidden'; h.name = 'paper_id'; h.value = d.id; form.append(h); cfg.paperId = d.id; history.replaceState(null, '', d.url); }
        cfg.updated = Date.now() / 1000;
        clearTimeout(draftTimer);
        if (revision === sent) { dirty = false; state('محفوظ ✓'); } else { changed(); }
        store('readwrite', s => s.delete(oldKey)).catch(() => {});
        message('تم حفظ الاختبار. تجده في «الاختبارات المحفوظة» وتستطيع العودة إليه متى شئت.', true);
        const link = node('a', 'alert-link ms-2', 'معاينة وطباعة / نماذج / ورقة إجابة / Word'); link.href = d.print_url; link.target = '_blank'; $('save-message').append(' ', link);
      })
      .catch(err => { fail((err && err.message) || 'تعذر الاتصال. عملك محفوظ كمسودة على هذا الجهاز.'); state('لم يُحفظ على الخادم'); })
      .finally(() => { saving = false; $('save-button').disabled = false; });
  });
  document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.code === 'KeyS') { e.preventDefault(); form.requestSubmit(); } });
  form.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.tagName === 'INPUT') e.preventDefault(); });

  /* keep the editor bar below the site's own sticky header */
  function placeBar() { const top = document.querySelector('.top-bar'); const bar = document.querySelector('.exam-bar'); bar.style.top = window.innerWidth > 700 && top && getComputedStyle(top).position === 'sticky' ? top.offsetHeight + 'px' : ''; }
  window.addEventListener('resize', placeBar); window.addEventListener('load', placeBar); placeBar();

  renderEditor();
})();
