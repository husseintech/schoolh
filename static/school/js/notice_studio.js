(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const cfg = $('studio').dataset;
  const text = $('noticeText'), title = $('noticeTitle'), theme = $('theme'), size = $('size');
  const canvas = $('poster'), ctx = canvas.getContext('2d');
  const SIZES = { portrait: [1080, 1350], square: [1080, 1080], story: [1080, 1920] };
  const THEMES = {
    honor:    { name: 'تهنئة وتفوق', title: 'تهنئة وتقدير', bg: ['#14532d', '#052e1b'], accent: '#f6d27a', ink: '#ffffff', card: 'rgba(255,255,255,.09)' },
    parents:  { name: 'أولياء الأمور', title: 'دعوة لأولياء الأمور الكرام', bg: ['#0f766e', '#083f46'], accent: '#ffd88a', ink: '#ffffff', card: 'rgba(255,255,255,.10)' },
    exams:    { name: 'امتحانات', title: 'تنويه بخصوص الامتحانات', bg: ['#312e81', '#14123f'], accent: '#a5f3fc', ink: '#ffffff', card: 'rgba(255,255,255,.09)' },
    activity: { name: 'نشاط وفعالية', title: 'ندعوكم لمشاركتنا', bg: ['#c2410c', '#6b1d12'], accent: '#fde68a', ink: '#ffffff', card: 'rgba(255,255,255,.12)' },
    national: { name: 'مناسبة وطنية', title: 'في ذكرى وطنية غالية', bg: ['#1f2421', '#0b0d0c'], accent: '#ffffff', ink: '#ffffff', card: 'rgba(255,255,255,.08)', flag: true },
    religious:{ name: 'مناسبة دينية', title: 'تهنئة مباركة', bg: ['#4c1d57', '#1e0b2b'], accent: '#f3cf7a', ink: '#ffffff', card: 'rgba(255,255,255,.08)' },
    general:  { name: 'إعلان مدرسي', title: 'إعلان مهم', bg: ['#fffdf7', '#e6eefb'], accent: '#1556a5', ink: '#10264a', card: 'rgba(255,255,255,.80)' }
  };
  // الترتيب مهم: أول تطابق هو المعتمد
  const RULES = [
    ['parents', /أولياء|اولياء|الأهالي|الاهالي|مجلس الآباء/],
    ['exams', /امتحان|اختبار/],
    ['religious', /رمضان|عيد الفطر|عيد الأضحى|عيد الاضحى|المولد|الهجرة|الإسراء|الاسراء|الحج/],
    ['national', /وطني|الاستقلال|الأرض|الارض|الأسير|الاسير|الشهيد|النكبة|العلم الفلسطيني/],
    ['honor', /تهنئ|نهنئ|تبارك|نبارك|مبارك|تكريم|المتفوق|فوز|المركز الأول/],
    ['activity', /نشاط|فعالية|رحلة|مسابقة|بطولة|معرض|يوم مفتوح|ورشة|احتفال/]
  ];
  let background = null, logo = null, titleEdited = false;
  const schoolName = /^\s*مدرسة/.test(cfg.school) ? cfg.school.trim() : 'مدرسة ' + cfg.school.trim();

  const detect = (s) => (RULES.find(([, re]) => re.test(s)) || ['general'])[0];
  const currentKey = () => (theme.value === 'auto' ? detect(text.value + ' ' + title.value) : theme.value);

  function compose() {
    const raw = text.value.trim();
    const lines = raw.split(/\n+/).map((l) => l.trim()).filter(Boolean);
    let body = raw, auto = THEMES[currentKey()].title;
    // سطر أول قصير يليه نص: يعتبر عنواناً
    if (lines.length > 1 && lines[0].length <= 45) { auto = lines[0]; body = lines.slice(1).join('\n'); }
    if (!titleEdited) title.value = raw ? auto : '';
    else if (lines.length > 1 && lines[0] === title.value.trim()) body = lines.slice(1).join('\n');
    return { title: title.value.trim(), body };
  }

  function wrap(s, maxWidth) {
    const out = [];
    s.split('\n').forEach((para) => {
      let line = '';
      para.split(/\s+/).filter(Boolean).forEach((word) => {
        const next = line ? line + ' ' + word : word;
        if (line && ctx.measureText(next).width > maxWidth) { out.push(line); line = word; } else line = next;
      });
      if (line) out.push(line);
    });
    return out;
  }

  // يصغّر الخط حتى يتسع النص كاملاً، دون قص أي كلمة
  function fit(s, family, weight, start, maxWidth, maxHeight, ratio) {
    for (let px = start; ; px -= 2) {
      ctx.font = `${weight} ${px}px ${family}`;
      const lines = wrap(s, maxWidth);
      const widest = Math.max(0, ...lines.map((l) => ctx.measureText(l).width));
      const height = lines.length * px * ratio;
      if ((height <= maxHeight && widest <= maxWidth) || px <= 14) return { px, lines, height, font: ctx.font, step: px * ratio };
    }
  }

  // يوازن طول الأسطر حتى لا تبقى كلمة وحيدة في السطر الأخير
  function balance(s, block, maxWidth) {
    ctx.font = block.font;
    if (block.lines.length < 2 || s.includes('\n')) return block.lines;
    let best = block.lines;
    for (let w = maxWidth - 20; w > maxWidth * 0.55; w -= 20) {
      const lines = wrap(s, w);
      if (lines.length !== block.lines.length || lines.some((l) => ctx.measureText(l).width > w)) break;
      best = lines;
    }
    return best;
  }

  function star(x, y, r) {
    ctx.beginPath();
    for (let i = 0; i < 16; i++) {
      const a = (Math.PI / 8) * i, d = i % 2 ? r * 0.76 : r;
      ctx[i ? 'lineTo' : 'moveTo'](x + Math.cos(a) * d, y + Math.sin(a) * d);
    }
    ctx.closePath();
  }

  function roundRect(x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  function render() {
    const content = compose(), key = currentKey(), t = THEMES[key];
    const [W, H] = SIZES[size.value];
    canvas.width = W; canvas.height = H;
    ctx.direction = 'rtl'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    const g = ctx.createLinearGradient(0, 0, W * 0.4, H);
    g.addColorStop(0, t.bg[0]); g.addColorStop(1, t.bg[1]);
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    if (background) {
      const k = Math.max(W / background.width, H / background.height);
      ctx.drawImage(background, (W - background.width * k) / 2, (H - background.height * k) / 2, background.width * k, background.height * k);
      ctx.globalAlpha = 0.72; ctx.fillStyle = g; ctx.fillRect(0, 0, W, H); ctx.globalAlpha = 1;
    }
    // زخرفة نجمية في الزوايا
    ctx.save(); ctx.strokeStyle = t.accent; ctx.lineWidth = 3;
    [[0, 0], [W, 0], [0, H], [W, H]].forEach(([x, y]) => {
      [90, 150, 215, 285].forEach((r, i) => { ctx.globalAlpha = 0.26 - i * 0.05; star(x, y, r); ctx.stroke(); });
    });
    ctx.restore();
    ctx.strokeStyle = t.accent; ctx.lineWidth = 4; roundRect(34, 34, W - 68, H - 68, 28); ctx.stroke();
    ctx.globalAlpha = 0.4; ctx.lineWidth = 2; roundRect(48, 48, W - 96, H - 96, 20); ctx.stroke(); ctx.globalAlpha = 1;
    if (t.flag) ['#000000', '#ffffff', '#149954'].forEach((c, i) => { ctx.fillStyle = c; ctx.fillRect(50, 50 + i * 14, W - 100, 14); });
    if (t.flag) { ctx.fillStyle = '#e4312b'; ctx.beginPath(); ctx.moveTo(W - 50, 50); ctx.lineTo(W - 190, 71); ctx.lineTo(W - 50, 92); ctx.fill(); }

    // الترويسة: شعار صغير في الأعلى وتحته اسم المدرسة
    const cy = t.flag ? 168 : 138, lr = 68;
    ctx.fillStyle = '#ffffff'; ctx.beginPath(); ctx.arc(W / 2, cy, lr, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = t.accent; ctx.lineWidth = 5; ctx.stroke();
    if (logo) {
      const k = (lr * 1.65) / Math.max(logo.width, logo.height);
      ctx.save(); ctx.beginPath(); ctx.arc(W / 2, cy, lr - 5, 0, Math.PI * 2); ctx.clip();
      ctx.drawImage(logo, W / 2 - (logo.width * k) / 2, cy - (logo.height * k) / 2, logo.width * k, logo.height * k);
      ctx.restore();
    } else { ctx.fillStyle = t.bg[1] === '#e6eefb' ? t.accent : t.bg[0]; star(W / 2, cy, 40); ctx.fill(); }
    const nameY = cy + lr + 40;
    const school = fit(schoolName, '"Tajawal", Tahoma', '800', 44, W - 180, 66, 1.35);
    ctx.fillStyle = t.ink; ctx.font = school.font; ctx.fillText(school.lines.join(' '), W / 2, nameY);

    // العنوان داخل شريط بلون مميز
    const footerTop = H - 128;
    const heading = content.title || 'عنوان الإعلان';
    let head = fit(heading, '"Tajawal", Tahoma', '800', 80, W - 200, H * 0.17, 1.35);
    const single = fit(heading, '"Tajawal", Tahoma', '800', 80, W - 200, 80 * 1.35, 1.35);
    if (single.lines.length === 1 && single.px >= 58) head = single;
    head.lines = balance(heading, head, W - 200);
    let y = nameY + 48;
    const bandH = head.height + 34;
    ctx.fillStyle = t.accent; roundRect(70, y, W - 140, bandH, 26); ctx.fill();
    ctx.fillStyle = t.bg[1] === '#e6eefb' ? '#ffffff' : t.bg[1]; ctx.font = head.font;
    head.lines.forEach((l, i) => ctx.fillText(l, W / 2, y + 17 + head.step * (i + 0.5)));
    y += bandH + 26;

    // نص الإعلان: يأخذ كل المساحة المتبقية وبأكبر خط يتسع لها
    const boxH = footerTop - 18 - y, boxX = 64, boxW = W - 128;
    ctx.fillStyle = t.card; roundRect(boxX, y, boxW, boxH, 30); ctx.fill();
    const body = content.body || 'اكتب نص الإعلان ليظهر هنا';
    const biggest = size.value === 'story' ? 124 : 112;
    let copy = fit(body, '"Tajawal", Tahoma', '700', biggest, boxW - 72, boxH - 48, 1.55);
    if (copy.px < 40) copy = fit(body, '"Tajawal", Tahoma', '700', biggest, boxW - 56, boxH - 28, 1.35);
    copy.lines = balance(body, copy, boxW - 72);
    const alignRight = copy.lines.length > 7;
    ctx.fillStyle = t.ink; ctx.font = copy.font; ctx.textAlign = alignRight ? 'right' : 'center';
    const textX = alignRight ? boxX + boxW - 36 : W / 2;
    copy.lines.forEach((l, i) => ctx.fillText(l, textX, y + (boxH - copy.height) / 2 + copy.step * (i + 0.5)));

    // التذييل: التوقيع يسارا والشعار اللفظي يمينا
    ctx.fillStyle = t.accent; ctx.globalAlpha = 0.55; ctx.fillRect(80, footerTop, W - 160, 2); ctx.globalAlpha = 1;
    const footY = footerTop + 44;
    ctx.textAlign = 'left'; ctx.fillStyle = t.ink; ctx.font = '800 32px "Tajawal", Tahoma'; ctx.fillText(cfg.signature, 82, footY, W * 0.56);
    ctx.textAlign = 'right'; ctx.fillStyle = t.accent; ctx.font = '700 28px "Tajawal", Tahoma'; ctx.fillText(cfg.motto, W - 82, footY, W * 0.32);
    ctx.textAlign = 'center';
    $('detected').textContent = t.name;
    $('fitHint').textContent = copy.px < 30 ? 'النص طويل وسيظهر بخط صغير: اختصره أو اختر مقاس «قصة».' : '';
  }

  const loadImage = (src) => new Promise((resolve, reject) => {
    const im = new Image(); im.onload = () => resolve(im); im.onerror = reject; im.src = src;
  });

  // صورة PNG لا تتجاوز حد النشر في الخادم
  function exportPng(limit) {
    render();
    let scale = 1, url = canvas.toDataURL('image/png');
    while ((url.length * 3) / 4 > limit && scale > 0.45) {
      scale -= 0.08;
      const c = document.createElement('canvas');
      c.width = Math.round(canvas.width * scale); c.height = Math.round(canvas.height * scale);
      c.getContext('2d').drawImage(canvas, 0, 0, c.width, c.height);
      url = c.toDataURL('image/png');
    }
    return url;
  }

  const postText = () => { const c = compose(); return (c.title + '\n\n' + c.body).slice(0, 2000); };
  const save = () => { try { localStorage.setItem('adDraft', JSON.stringify({ t: text.value, h: titleEdited ? title.value : '', th: theme.value, s: size.value })); } catch (e) {} };
  const changed = () => { render(); save(); };

  try {
    const d = JSON.parse(localStorage.getItem('adDraft') || 'null');
    if (d) { text.value = d.t || ''; if (d.h) { title.value = d.h; titleEdited = true; } theme.value = d.th || 'auto'; size.value = d.s || 'portrait'; }
  } catch (e) {}

  text.addEventListener('input', changed);
  title.addEventListener('input', () => { titleEdited = title.value.trim() !== ''; changed(); });
  theme.addEventListener('change', changed);
  size.addEventListener('change', changed);
  $('download').addEventListener('click', () => {
    if (!text.value.trim()) { text.focus(); return; }
    const a = document.createElement('a'); a.download = 'school-announcement.png'; a.href = exportPng(8e6); a.click();
  });
  const posterFile = () => {
    const bytes = atob(exportPng(5e6).split(',')[1]);
    return new File([Uint8Array.from(bytes, (ch) => ch.charCodeAt(0))], 'school-announcement.png', { type: 'image/png' });
  };
  // WhatsApp has no web API for groups: phones use the share sheet, computers copy the image for WhatsApp Web.
  $('waShare').addEventListener('click', async () => {
    const status = $('shareStatus');
    if (!text.value.trim()) { text.focus(); return; }
    const file = posterFile();
    status.textContent = '';
    if (/Android|iPhone|iPad|iPod/i.test(navigator.userAgent) && navigator.canShare && navigator.canShare({ files: [file] })) {
      try { await navigator.share({ files: [file], text: postText() }); status.textContent = 'تأكد في واتساب من إتمام الإرسال.'; return; }
      catch (error) { if (error.name === 'AbortError') return; }
    }
    let message;
    try {
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': file })]);
      message = 'تم نسخ الصورة. افتح واتساب، اختر المجموعة، ثم اضغط Ctrl+V وأرسل. ';
    } catch (error) {
      const a = document.createElement('a'); a.download = file.name; a.href = URL.createObjectURL(file); a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
      message = 'تم تنزيل الصورة. افتح واتساب، اختر المجموعة، ثم أرفق الصورة وأرسل. ';
    }
    const link = document.createElement('a'); link.href = 'https://web.whatsapp.com/'; link.target = '_blank'; link.rel = 'noopener'; link.textContent = 'افتح واتساب ويب';
    status.replaceChildren(message, link);
  });
  $('clear').addEventListener('click', () => { text.value = ''; title.value = ''; titleEdited = false; theme.value = 'auto'; background = null; changed(); text.focus(); });
  $('aiBackground').addEventListener('click', async (event) => {
    const button = event.currentTarget, status = $('aiStatus');
    button.disabled = true; status.textContent = 'يجري إنشاء الخلفية، قد يستغرق ذلك دقيقة…';
    try {
      const response = await fetch(cfg.backgroundUrl, {
        method: 'POST', credentials: 'same-origin',
        headers: { 'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]').value },
        body: new URLSearchParams({ kind: THEMES[currentKey()].name, palette: currentKey() === 'general' ? 'light' : 'blue' })
      });
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || 'تعذر توليد الخلفية.');
      background = await loadImage(result.image_data); render(); status.textContent = 'تمت إضافة الخلفية.';
    } catch (error) { status.textContent = error.message || 'تعذر توليد الخلفية.'; }
    finally { button.disabled = false; }
  });

  // In-page confirmation: some embedded browsers silently dismiss window.confirm().
  const publishForm = $('publishForm');
  if (publishForm) {
    const button = $('publishButton'), label = button.textContent;
    let armedAt = 0, timer = null;
    const disarm = () => { armedAt = 0; clearTimeout(timer); button.textContent = label; button.classList.remove('armed'); };
    [text, title, theme, size].forEach((el) => el.addEventListener('input', disarm));
    publishForm.addEventListener('submit', (event) => {
      event.preventDefault();
      if (!text.value.trim()) { text.focus(); return; }
      if (!armedAt) {
        armedAt = Date.now();
        button.textContent = 'راجعت الإعلان؟ اضغط مرة ثانية للنشر';
        button.classList.add('armed');
        timer = setTimeout(disarm, 10000);
        return;
      }
      if (Date.now() - armedAt < 800) return; // ignore accidental double-clicks
      clearTimeout(timer);
      $('publishImageData').value = exportPng(1.4 * 1024 * 1024);
      $('publishMessage').value = postText();
      $('confirmPublish').value = 'yes';
      button.disabled = true;
      button.textContent = 'جاري النشر…';
      publishForm.submit();
    });
  }

  render();
  if (document.fonts) Promise.all(['700 40px "Tajawal"', '800 40px "Tajawal"'].map((f) => document.fonts.load(f, 'مدرسة abc 123'))).then(render, render);
  if (cfg.logoUrl) loadImage(cfg.logoUrl).then((im) => { logo = im; render(); }, () => {});
})();
