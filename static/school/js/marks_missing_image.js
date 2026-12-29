/* زر «صورة النقص»: يرسم صورة باسم المعلم فيها الطلاب الذين لم تُدخل علاماتهم، لكل مبحث وشعبة وامتحان. */
(function () {
    'use strict';
    var source = document.getElementById('missingImageData');
    var modalEl = document.getElementById('missingImageModal');
    if (!source || !modalEl) return;
    var data = JSON.parse(source.textContent);
    var byId = function (id) { return document.getElementById(id); };
    var whole = byId('missingImageWhole'), preview = byId('missingImagePreview');
    var saveBtn = byId('missingImageSave'), shareBtn = byId('missingImageShare');
    document.body.appendChild(modalEl);

    var WIDTH = 1080, PAD = 48, FONT = 'Tajawal, "Segoe UI", Tahoma, sans-serif';
    var current = null, file = null, url = '', turn = 0;

    function countText(n) {
        if (n === 1) return 'طالب واحد';
        if (n === 2) return 'طالبان';
        var rest = n % 100;
        return n + (rest >= 3 && rest <= 10 ? ' طلاب' : rest >= 11 ? ' طالباً' : ' طالب');
    }

    /* المباحث بعد حذف غير المُدخل للشعبة كاملة إن لم يُطلب */
    function pick(subjects, withWhole) {
        return subjects.map(function (s) {
            return {subject: s.subject, sections: s.sections.map(function (c) {
                return {name: c.name, exams: c.exams.filter(function (e) { return withWhole || !e.whole; })};
            }).filter(function (c) { return c.exams.length; })};
        }).filter(function (s) { return s.sections.length; });
    }

    function countExams(subjects, isWhole) {
        var n = 0;
        subjects.forEach(function (s) { s.sections.forEach(function (c) { c.exams.forEach(function (e) {
            if (e.whole === isWhole) n++;
        }); }); });
        return n;
    }

    /* يرسم كل شيء ويعيد الارتفاع. يُستدعى مرتين: للقياس ثم للرسم. */
    function paint(ctx, teacher, subjects, height) {
        var right = WIDTH - PAD, inner = WIDTH - 2 * PAD, y;
        ctx.direction = 'rtl';
        ctx.textBaseline = 'middle';

        function text(value, x, yy, size, weight, color, max, align) {
            ctx.textAlign = align || 'right';
            ctx.fillStyle = color;
            do { ctx.font = weight + ' ' + size + 'px ' + FONT; size--; }
            while (max && size > 14 && ctx.measureText(value).width > max);
            ctx.fillText(value, x, yy, max || undefined);
            return ctx.measureText(value).width;
        }
        function box(x, yy, w, h, r, fill) {
            ctx.beginPath();
            ctx.moveTo(x + r, yy);
            ctx.arcTo(x + w, yy, x + w, yy + h, r); ctx.arcTo(x + w, yy + h, x, yy + h, r);
            ctx.arcTo(x, yy + h, x, yy, r); ctx.arcTo(x, yy, x + w, yy, r);
            ctx.closePath();
            ctx.fillStyle = fill; ctx.fill();
        }

        ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, WIDTH, height);
        ctx.fillStyle = '#0d1b2a'; ctx.fillRect(0, 0, WIDTH, 226);
        ctx.fillStyle = '#fbbf24'; ctx.fillRect(0, 226, WIDTH, 6);
        text(data.school, right, 48, 28, 500, '#cbd5e1', inner);
        text('المعلم: ' + teacher, right, 108, 50, 900, '#ffffff', inner);
        text('العلامات الناقصة — ' + data.semester + ' ' + data.year, right, 176, 30, 700, '#fbbf24', inner - 220);
        text(data.date, PAD, 176, 26, 500, '#cbd5e1', 200, 'left');
        y = 268;

        subjects.forEach(function (s) {
            text(s.subject, right, y + 24, 40, 900, '#1e3a5f', inner);
            y += 62;
            s.sections.forEach(function (c) {
                box(PAD, y, inner, 54, 12, '#e8eef7');
                text('الشعبة ' + c.name, right - 20, y + 29, 30, 900, '#0d1b2a', inner - 40);
                y += 72;
                c.exams.forEach(function (e) {
                    var label = e.whole ? 'غير مُدخل للشعبة كاملة (' + countText(e.total) + ')'
                                        : 'ناقص ' + countText(e.missing) + ' من ' + e.total;
                    ctx.font = '900 26px ' + FONT;
                    var w = ctx.measureText(label).width + 36;
                    box(PAD, y, w, 44, 22, e.whole ? '#fee2e2' : '#fef3c7');
                    text(label, PAD + w / 2, y + 24, 26, 900, e.whole ? '#991b1b' : '#92400e', 0, 'center');
                    text(e.exam || 'علامة الفصل', right - 20, y + 24, 29, 700, '#334155', inner - w - 40);
                    y += 58;
                    var col = (inner - 40) / 2, half = Math.ceil(e.names.length / 2);
                    if (e.names.length <= 3) { col = inner - 40; half = e.names.length; }
                    e.names.forEach(function (name, i) {
                        var x = right - 20 - (i >= half ? col : 0), yy = y + (i % half) * 44 + 20;
                        text((i + 1) + '.', x, yy, 27, 700, '#64748b');
                        text(name, x - 50, yy, 29, 500, '#0f172a', col - 66);
                    });
                    y += half * 44 + 16;
                });
                y += 10;
            });
            y += 14;
        });
        ctx.fillStyle = '#e2e8f0'; ctx.fillRect(PAD, y, inner, 2);
        text('يرجى استكمال إدخال العلامات الناقصة. حسب آخر مزامنة مع الإيسكول.', right, y + 34, 24, 500, '#64748b', inner);
        return y + 68;
    }

    function fonts() {
        if (!document.fonts || !document.fonts.load) return Promise.resolve();
        var load = Promise.all([500, 700, 900].map(function (w) { return document.fonts.load(w + ' 30px Tajawal', 'ناقص 123'); }));
        return Promise.race([load, new Promise(function (done) { setTimeout(done, 4000); })]).catch(function () {});
    }

    function makeBlob(teacher, subjects) {
        return fonts().then(function () {
            var canvas = document.createElement('canvas');
            canvas.width = WIDTH; canvas.height = 10;
            var height = Math.ceil(paint(canvas.getContext('2d'), teacher, subjects, 10));
            /* حد مساحة الصورة في متصفح الآيفون نحو 16 مليون نقطة */
            var scale = Math.min(2, Math.sqrt(16000000 / (WIDTH * height)), 16000 / height);
            canvas.width = Math.floor(WIDTH * scale); canvas.height = Math.floor(height * scale);
            var ctx = canvas.getContext('2d');
            ctx.scale(scale, scale);
            paint(ctx, teacher, subjects, height);
            return new Promise(function (resolve, reject) {
                canvas.toBlob(function (b) { if (b) resolve(b); else reject(new Error('empty image')); }, 'image/png');
            });
        });
    }

    function refresh() {
        var mine = ++turn, teacher = current;
        var subjects = pick(data.teachers[teacher], whole.checked);
        file = null;
        saveBtn.disabled = true; shareBtn.hidden = true; preview.hidden = true;
        byId('missingImageEmpty').hidden = subjects.length > 0;
        if (!subjects.length) return;
        makeBlob(teacher, subjects).then(function (blob) {
            if (mine !== turn) return;
            var name = ('نقص العلامات - ' + teacher).replace(/[\\/:*?"<>|]+/g, ' ') + '.png';
            file = new File([blob], name, {type: 'image/png'});
            if (url) URL.revokeObjectURL(url);
            url = URL.createObjectURL(blob);
            preview.src = url; preview.alt = 'صورة العلامات الناقصة للمعلم ' + teacher; preview.hidden = false;
            saveBtn.disabled = false;
            shareBtn.hidden = !(navigator.canShare && navigator.canShare({files: [file]}));
        }).catch(function (e) {
            console.error(e);
            if (mine === turn) alert('تعذر إنشاء الصورة، أعد تحميل الصفحة وحاول مرة أخرى');
        });
    }

    document.addEventListener('click', function (ev) {
        var btn = ev.target.closest('[data-missing-image]');
        if (!btn) return;
        current = btn.getAttribute('data-missing-image');
        var subjects = data.teachers[current], wholeCount = countExams(subjects, true);
        byId('missingImageTitle').textContent = 'صورة النقص: ' + current;
        byId('missingImageWholeBox').hidden = !wholeCount;
        byId('missingImageWholeCount').textContent = wholeCount;
        whole.checked = !countExams(subjects, false);      /* لا نقص جزئياً: نعرض غير المُدخل كاملاً */
        refresh();
        window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
    });
    whole.addEventListener('change', refresh);
    saveBtn.addEventListener('click', function () {
        if (!file) return;
        var a = document.createElement('a');
        a.href = url; a.download = file.name;
        document.body.appendChild(a); a.click(); a.remove();
    });
    shareBtn.addEventListener('click', function () {
        if (file) navigator.share({files: [file]}).catch(function () {});
    });
})();
