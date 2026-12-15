(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const cfg = $('studio').dataset;
  const text = $('noticeText'), title = $('noticeTitle'), theme = $('theme'), size = $('size');
  const canvas = $('poster'), ctx = canvas.getContext('2d');
  const SIZES = { portrait: [1080, 1350], square: [1080, 1080], story: [1080, 1920] };
  const THEMES = {
    birthday: { name: 'عيد ميلاد', title: 'كل عام وأنتم بخير', bg: ['#c2255c', '#3b1c63'], accent: '#ffd166', ink: '#ffffff', card: '#fff7ec', birthday: true },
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
    ['birthday', /أعياد الميلاد|اعياد الميلاد|عيد ميلاد|مواليد/],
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


  // ===== تصميم أعياد الميلاد: هوية مختلفة، وصورة أطول تتسع لكل الأسماء كاملة =====
  function seeded(seed) { let v = seed; return () => { v = (v * 16807) % 2147483647; return v / 2147483647; }; }

  function balloon(x, y, r, color) {
    ctx.strokeStyle = 'rgba(255,255,255,.55)'; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.moveTo(x, y + r * 1.25); ctx.bezierCurveTo(x - 14, y + r * 2, x + 16, y + r * 2.5, x, y + r * 3.2); ctx.stroke();
    ctx.fillStyle = color; ctx.beginPath(); ctx.ellipse(x, y, r, r * 1.2, 0, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.moveTo(x - 9, y + r * 1.2 + 12); ctx.lineTo(x + 9, y + r * 1.2 + 12); ctx.lineTo(x, y + r * 1.2); ctx.closePath(); ctx.fill();
    ctx.fillStyle = 'rgba(255,255,255,.4)'; ctx.beginPath(); ctx.ellipse(x - r * 0.36, y - r * 0.45, r * 0.16, r * 0.3, -0.5, 0, Math.PI * 2); ctx.fill();
  }

  function cake(cx, top) {
    const tier = (w, h, y, color, icing) => {
      ctx.fillStyle = color; roundRect(cx - w / 2, y, w, h, 14); ctx.fill();
      ctx.fillStyle = icing; roundRect(cx - w / 2 - 6, y, w + 12, 30, 15); ctx.fill();
      for (let x = cx - w / 2 + 14; x < cx + w / 2 - 6; x += 44) {
        ctx.beginPath(); ctx.arc(x + 10, y + 30, 14, 0, Math.PI * 2); ctx.fill();
        ctx.fillRect(x - 4, y + 24, 28, 8);
      }
    };
    ctx.fillStyle = 'rgba(0,0,0,.18)'; ctx.beginPath(); ctx.ellipse(cx, top + 372, 260, 22, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#ffffff'; ctx.beginPath(); ctx.ellipse(cx, top + 356, 250, 24, 0, 0, Math.PI * 2); ctx.fill();
    tier(400, 112, top + 244, '#ff8fb8', '#ffffff');
    tier(300, 92, top + 152, '#ffd36e', '#fff4d6');
    tier(200, 84, top + 70, '#7ee0cf', '#e9fffa');
    const dots = seeded(77);
    ['#ffffff', '#ff5fa2', '#5b2a86', '#ffd166'].forEach((c, k) => {
      ctx.fillStyle = c;
      for (let i = 0; i < 9; i++) { ctx.beginPath(); ctx.arc(cx - 190 + dots() * 380, top + 290 + dots() * 55, 4.5, 0, Math.PI * 2); ctx.fill(); }
    });
    [-60, 0, 60].forEach((dx, i) => {
      const x = cx + dx, y = top + 70;
      ctx.fillStyle = ['#ff5fa2', '#4dabf7', '#ffd166'][i]; roundRect(x - 8, y - 62, 16, 62, 4); ctx.fill();
      const glow = ctx.createRadialGradient(x, y - 84, 4, x, y - 84, 46);
      glow.addColorStop(0, 'rgba(255,214,102,.55)'); glow.addColorStop(1, 'rgba(255,214,102,0)');
      ctx.fillStyle = glow; ctx.fillRect(x - 50, y - 130, 100, 100);
      ctx.fillStyle = '#ff9f1c'; ctx.beginPath(); ctx.moveTo(x, y - 112); ctx.bezierCurveTo(x + 22, y - 86, x + 16, y - 66, x, y - 64); ctx.bezierCurveTo(x - 16, y - 66, x - 22, y - 86, x, y - 112); ctx.fill();
      ctx.fillStyle = '#ffe066'; ctx.beginPath(); ctx.ellipse(x, y - 82, 7, 14, 0, 0, Math.PI * 2); ctx.fill();
    });
  }

  function renderBirthday(content, t) {
    const raw = text.value.split('\n').map((l) => l.trim()).filter(Boolean);
    const names = raw.filter((l) => /^[•\-*]/.test(l)).map((l) => {
      const body = l.replace(/^[•\-*]\s*/, ''), at = body.lastIndexOf(' - ');
      return at > 0 ? { name: body.slice(0, at).trim(), cls: body.slice(at + 3).trim() } : { name: body, cls: '' };
    });
    const others = raw.filter((l) => !/^[•\-*]/.test(l));
    const subtitle = others[0] || '', wish = others.length > 1 ? others[others.length - 1] : '';
    const extras = others.slice(1, -1);
    const W = 1080, rowH = 108, listH = Math.max(names.length, 3) * rowH + 64;
    const top = 1050, footer = 150;
    let H = top + listH + (extras.length ? 70 : 0) + footer;
    H = Math.max(H, size.value === 'story' ? 1920 : 1500);
    canvas.width = W; canvas.height = H;
    ctx.direction = 'rtl'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    const g = ctx.createLinearGradient(0, 0, W * 0.3, H);
    g.addColorStop(0, '#d6336c'); g.addColorStop(0.55, '#8a2fa0'); g.addColorStop(1, '#3b1c63');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    const rays = ctx.createRadialGradient(W / 2, 520, 40, W / 2, 520, 760);
    rays.addColorStop(0, 'rgba(255,214,102,.40)'); rays.addColorStop(1, 'rgba(255,214,102,0)');
    ctx.fillStyle = rays; ctx.fillRect(0, 0, W, H);
    const rnd = seeded(2024), palette = ['#ffd166', '#4dabf7', '#ffffff', '#69db7c', '#ff8787', '#da77f2'];
    for (let i = 0; i < Math.round(H / 7); i++) {
      ctx.save(); ctx.translate(rnd() * W, rnd() * H); ctx.rotate(rnd() * 6.28);
      ctx.globalAlpha = 0.35 + rnd() * 0.5; ctx.fillStyle = palette[Math.floor(rnd() * palette.length)];
      if (rnd() < 0.5) ctx.fillRect(-7, -3, 14 + rnd() * 8, 6); else { ctx.beginPath(); ctx.arc(0, 0, 4 + rnd() * 4, 0, 6.28); ctx.fill(); }
      ctx.restore();
    }
    ctx.globalAlpha = 1;
    // الرايات في الأعلى
    ctx.strokeStyle = 'rgba(255,255,255,.7)'; ctx.lineWidth = 3;
    const flag = (x, y, c) => { ctx.fillStyle = c; ctx.beginPath(); ctx.moveTo(x - 26, y); ctx.lineTo(x + 26, y); ctx.lineTo(x, y + 64); ctx.closePath(); ctx.fill(); };
    ctx.beginPath(); for (let x = 0; x <= W; x += 20) { const y = 26 + 36 * Math.sin((x / W) * Math.PI); ctx[x ? 'lineTo' : 'moveTo'](x, y); } ctx.stroke();
    for (let x = 40; x < W; x += 76) flag(x, 26 + 36 * Math.sin((x / W) * Math.PI), palette[(x / 76 | 0) % palette.length]);
    balloon(96, 400, 56, '#ffd166'); balloon(W - 96, 430, 60, '#4dabf7'); balloon(180, 640, 44, '#69db7c'); balloon(W - 180, 660, 46, '#ff8787');
    // الشعار واسم المدرسة
    const cy = 165, lr = 56;
    ctx.fillStyle = '#ffffff'; ctx.beginPath(); ctx.arc(W / 2, cy, lr, 0, 6.28); ctx.fill();
    if (logo) {
      const k = (lr * 1.65) / Math.max(logo.width, logo.height);
      ctx.save(); ctx.beginPath(); ctx.arc(W / 2, cy, lr - 4, 0, 6.28); ctx.clip();
      ctx.drawImage(logo, W / 2 - (logo.width * k) / 2, cy - (logo.height * k) / 2, logo.width * k, logo.height * k); ctx.restore();
    } else { ctx.fillStyle = '#c2255c'; star(W / 2, cy, 34); ctx.fill(); }
    ctx.fillStyle = '#ffffff'; ctx.font = '800 38px "Tajawal", Tahoma'; ctx.fillText(schoolName, W / 2, cy + lr + 36, W - 360);
    cake(W / 2, 322);
    // العنوان
    const heading = content.title || 'كل عام وأنتم بخير';
    let hp = 122; ctx.font = `400 ${hp}px "Lalezar", "Baloo Bhaijaan 2", Tajawal, Tahoma`;
    while (ctx.measureText(heading).width > W - 160 && hp > 50) { hp -= 4; ctx.font = `400 ${hp}px "Lalezar", "Baloo Bhaijaan 2", Tajawal, Tahoma`; }
    ctx.lineJoin = 'round'; ctx.lineWidth = 14; ctx.strokeStyle = '#7a1f5c'; ctx.strokeText(heading, W / 2, 792);
    ctx.fillStyle = '#ffd166'; ctx.fillText(heading, W / 2, 792);
    if (subtitle) {
      const sub = fit(subtitle, '"Tajawal", Tahoma', '700', 34, W - 200, 110, 1.4);
      ctx.fillStyle = '#ffffff'; ctx.font = sub.font;
      sub.lines.forEach((l, i) => ctx.fillText(l, W / 2, 946 + sub.step * (i + 0.5) - sub.height / 2));
    }
    // بطاقة الأسماء
    ctx.fillStyle = 'rgba(0,0,0,.18)'; roundRect(64, top + 8, W - 128, listH, 44); ctx.fill();
    ctx.fillStyle = t.card; roundRect(60, top, W - 120, listH, 44); ctx.fill();
    ctx.strokeStyle = '#ffd166'; ctx.lineWidth = 6; roundRect(60, top, W - 120, listH, 44); ctx.stroke();
    const tints = ['#ffe3ee', '#e3f4ff', '#fff1c9', '#e6fbe9'];
    const shown = names.length ? names : [{ name: 'اكتب الأسماء هنا', cls: '' }];
    shown.forEach((n, i) => {
      const y = top + 32 + i * rowH;
      ctx.fillStyle = tints[i % tints.length]; roundRect(96, y + 8, W - 192, rowH - 16, 34); ctx.fill();
      ctx.fillStyle = ['#ff5fa2', '#4dabf7', '#f5a524', '#40c057'][i % 4]; ctx.beginPath(); ctx.arc(W - 142, y + rowH / 2, 22, 0, 6.28); ctx.fill();
      ctx.fillStyle = '#ffffff'; ctx.font = '800 24px "Tajawal", Tahoma'; ctx.fillText(String(i + 1), W - 142, y + rowH / 2 + 1);
      const room = W - 192 - 90 - (n.cls ? 190 : 20);
      let px = 52; ctx.font = `800 ${px}px "Tajawal", Tahoma`;
      while (ctx.measureText(n.name).width > room && px > 24) { px -= 2; ctx.font = `800 ${px}px "Tajawal", Tahoma`; }
      ctx.textAlign = 'right'; ctx.fillStyle = '#3b1c63'; ctx.fillText(n.name, W - 190, y + rowH / 2 + 1);
      if (n.cls) {
        ctx.textAlign = 'center'; ctx.fillStyle = '#7a1f5c'; roundRect(116, y + rowH / 2 - 26, 150, 52, 26); ctx.fill();
        ctx.fillStyle = '#ffffff'; ctx.font = '800 28px "Tajawal", Tahoma'; ctx.fillText(n.cls, 191, y + rowH / 2 + 1, 130);
      }
      ctx.textAlign = 'center';
    });
    let ey = top + listH + 38;
    extras.forEach((e) => { ctx.fillStyle = '#ffffff'; ctx.font = '700 32px "Tajawal", Tahoma'; ctx.fillText(e, W / 2, ey, W - 200); ey += 40; });
    // التذييل
    const fy = H - 96;
    if (wish && wish !== heading) { ctx.fillStyle = '#ffd166'; ctx.font = '800 38px "Tajawal", Tahoma'; ctx.fillText(wish, W / 2, fy - 28, W - 200); }
    ctx.fillStyle = 'rgba(255,255,255,.85)'; ctx.font = '700 28px "Tajawal", Tahoma'; ctx.fillText(cfg.signature, W / 2, fy + 28, W - 200);
    $('detected').textContent = t.name;
    $('fitHint').textContent = '';
  }

  function render() {
    const content = compose(), key = currentKey(), t = THEMES[key];
    if (t.birthday) return renderBirthday(content, t);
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
  if (document.fonts) Promise.all(['700 40px "Tajawal"', '800 40px "Tajawal"', '400 40px "Lalezar"'].map((f) => document.fonts.load(f, 'مدرسة abc 123'))).then(render, render);
  if (cfg.logoUrl) loadImage(cfg.logoUrl).then((im) => { logo = im; render(); }, () => {});
})();
