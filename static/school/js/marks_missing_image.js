/* زر «صورة النقص»: يرسم صورة باسم المعلم فيها الطلاب الذين لم تُدخل علاماتهم، لكل مبحث وشعبة وامتحان.
   وزر «ملف PDF لكل المعلمين»: الصور نفسها على صفحات A4، كل معلم يبدأ بصفحة جديدة. */
(function () {
    'use strict';
    var source = document.getElementById('missingImageData');
    var modalEl = document.getElementById('missingImageModal');
    if (!source || !modalEl) return;
    var data = JSON.parse(source.textContent);
    var byId = function (id) { return document.getElementById(id); };
    var whole = byId('missingImageWhole'), preview = byId('missingImagePreview');
    var saveBtn = byId('missingImageSave'), shareBtn = byId('missingImageShare'), webBtn = byId('missingImageWebBtn');
    document.body.appendChild(modalEl);

    var WIDTH = 1080, PAD = 48, RIGHT = WIDTH - PAD, INNER = WIDTH - 2 * PAD, TOP = 268, FOOTER = 68;
    var A4 = Math.round(WIDTH * 297 / 210), FONT = 'Tajawal, "Segoe UI", Tahoma, sans-serif';
    var ALL = {}, current = null, file = null, url = '', pictureUrl = '', turn = 0;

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

    function text(ctx, value, x, y, size, weight, color, max, align) {
        ctx.textAlign = align || 'right';
        ctx.fillStyle = color;
        do { ctx.font = weight + ' ' + size + 'px ' + FONT; size--; }
        while (max && size > 14 && ctx.measureText(value).width > max);
        ctx.fillText(value, x, y, max || undefined);
    }
    function box(ctx, x, y, w, h, r, fill) {
        ctx.beginPath();
        ctx.moveTo(x + r, y);
        ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
        ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r);
        ctx.closePath();
        ctx.fillStyle = fill; ctx.fill();
    }

    /* المحتوى قطعاً متتالية: لكل قطعة ارتفاع ودالة رسم. keep: لا تُترك وحدها آخر الصفحة. */
    function sectionBar(label) {
        return {h: 72, keep: true, draw: function (ctx, y) {
            box(ctx, PAD, y, INNER, 54, 12, '#e8eef7');
            text(ctx, label, RIGHT - 20, y + 29, 30, 900, '#0d1b2a', INNER - 40);
        }};
    }
    function examBlock(e) {
        return {h: 58, keep: e.names.length > 0, draw: function (ctx, y) {
            var label = e.whole ? 'غير مُدخل للشعبة كاملة (' + countText(e.total) + ')'
                                : 'ناقص ' + countText(e.missing) + ' من ' + e.total;
            ctx.font = '900 26px ' + FONT;
            var w = ctx.measureText(label).width + 36;
            box(ctx, PAD, y, w, 44, 22, e.whole ? '#fee2e2' : '#fef3c7');
            text(ctx, label, PAD + w / 2, y + 24, 26, 900, e.whole ? '#991b1b' : '#92400e', 0, 'center');
            text(ctx, e.exam || 'علامة الفصل', RIGHT - 20, y + 24, 29, 700, '#334155', INNER - w - 40);
        }};
    }
    function nameRow(names, row, rows, col) {
        return {h: 44, draw: function (ctx, y) {
            [row, row + rows].forEach(function (i, side) {
                if (i >= names.length) return;
                var x = RIGHT - 20 - side * col;
                text(ctx, (i + 1) + '.', x, y + 20, 27, 700, '#64748b');
                text(ctx, names[i], x - 50, y + 20, 29, 500, '#0f172a', col - 66);
            });
        }};
    }
    function blocksOf(subjects) {
        var blocks = [];
        subjects.forEach(function (s) {
            blocks.push({h: 62, keep: true, draw: function (ctx, y) {
                text(ctx, s.subject, RIGHT, y + 24, 40, 900, '#1e3a5f', INNER);
            }});
            s.sections.forEach(function (c) {
                blocks.push(sectionBar('الشعبة ' + c.name));
                c.exams.forEach(function (e) {
                    var twoColumns = e.names.length > 3;
                    var rows = twoColumns ? Math.ceil(e.names.length / 2) : e.names.length;
                    var items = [examBlock(e)];
                    for (var i = 0; i < rows; i++) items.push(nameRow(e.names, i, rows, twoColumns ? (INNER - 40) / 2 : INNER - 40));
                    items.forEach(function (b, i) {
                        /* أسماء الامتحان الواحد تبقى معاً في صفحة، إلا قائمة أطول من الصفحة */
                        if (rows <= 20) b.keep = i < items.length - 1;
                        b.again = s.subject + ' — الشعبة ' + c.name + (i && e.exam ? ' — ' + e.exam : '') + ' (تابع)';
                        blocks.push(b);
                    });
                    blocks[blocks.length - 1].h += 16;
                });
                blocks[blocks.length - 1].h += 10;
            });
            blocks[blocks.length - 1].h += 14;
        });
        return blocks;
    }

    /* يوزع القطع على صفحات لا يتجاوز ارتفاعها limit، ويعيد عنوان الشعبة أعلى الصفحة التالية */
    function paginate(blocks, limit) {
        var bottom = limit - FOOTER, pages = [], page = null;
        function open() { page = {blocks: [], end: TOP}; pages.push(page); }
        function put(b) { page.blocks.push({block: b, y: page.end}); page.end += b.h; }
        open();
        blocks.forEach(function (b, i) {
            var need = b.h;
            for (var j = i; blocks[j].keep && blocks[j + 1]; j++) need += blocks[j + 1].h;
            if (page.blocks.length && page.end + need > bottom) {
                open();
                if (b.again) put(sectionBar(b.again));
            }
            put(b);
        });
        return pages;
    }

    function paint(ctx, teacher, page, height, number) {
        ctx.direction = 'rtl';
        ctx.textBaseline = 'middle';
        ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, WIDTH, height);
        ctx.fillStyle = '#0d1b2a'; ctx.fillRect(0, 0, WIDTH, 226);
        ctx.fillStyle = '#fbbf24'; ctx.fillRect(0, 226, WIDTH, 6);
        text(ctx, data.school, RIGHT, 48, 28, 500, '#cbd5e1', INNER);
        text(ctx, 'المعلم: ' + teacher, RIGHT, 108, 50, 900, '#ffffff', INNER);
        text(ctx, 'العلامات الناقصة — ' + data.semester + ' ' + data.year, RIGHT, 176, 30, 700, '#fbbf24', INNER - 220);
        text(ctx, data.date, PAD, 176, 26, 500, '#cbd5e1', 200, 'left');
        page.blocks.forEach(function (item) { item.block.draw(ctx, item.y); });
        var y = height - FOOTER;
        ctx.fillStyle = '#e2e8f0'; ctx.fillRect(PAD, y, INNER, 2);
        text(ctx, 'يرجى استكمال إدخال العلامات الناقصة. حسب آخر مزامنة مع الإيسكول.', RIGHT, y + 34, 24, 500, '#64748b', INNER - 200);
        if (number) text(ctx, number, PAD, y + 34, 24, 700, '#64748b', 190, 'left');
    }

    function render(teacher, page, height, scale, type, number) {
        var canvas = document.createElement('canvas');
        canvas.width = Math.floor(WIDTH * scale); canvas.height = Math.floor(height * scale);
        var ctx = canvas.getContext('2d');
        ctx.scale(scale, scale);
        paint(ctx, teacher, page, height, number);
        return new Promise(function (resolve, reject) {
            canvas.toBlob(function (b) {
                if (!b) return reject(new Error('empty image'));
                b.pixels = [canvas.width, canvas.height];
                canvas.width = canvas.height = 0;            /* يحرر الذاكرة فوراً في الهاتف */
                resolve(b);
            }, type, 0.9);
        });
    }

    function fonts() {
        if (!document.fonts || !document.fonts.load) return Promise.resolve();
        var load = Promise.all([500, 700, 900].map(function (w) { return document.fonts.load(w + ' 30px Tajawal', 'ناقص 123'); }));
        return Promise.race([load, new Promise(function (done) { setTimeout(done, 4000); })]).catch(function () {});
    }

    function makeImage(teacher, subjects) {
        return fonts().then(function () {
            var page = paginate(blocksOf(subjects), Infinity)[0], height = page.end + FOOTER;
            /* حد مساحة الصورة في متصفح الآيفون نحو 16 مليون نقطة */
            var scale = Math.min(2, Math.sqrt(16000000 / (WIDTH * height)), 16000 / height);
            return render(teacher, page, height, scale, 'image/png');
        });
    }

    /* ملف PDF بسيط: كل صفحة A4 صورة JPEG واحدة */
    function buildPdf(images) {
        var parts = [], offsets = [], size = 0, W = 595.28, H = 841.89;
        function add(chunk) { parts.push(chunk); size += typeof chunk === 'string' ? chunk.length : chunk.size; }
        function object(n, body) { offsets[n] = size; add(n + ' 0 obj\n' + body); }
        add('%PDF-1.4\n');
        object(1, '<< /Type /Catalog /Pages 2 0 R >>\nendobj\n');
        object(2, '<< /Type /Pages /Count ' + images.length + ' /Kids [' +
            images.map(function (_, i) { return (3 + i * 3) + ' 0 R'; }).join(' ') + '] >>\nendobj\n');
        images.forEach(function (img, i) {
            var n = 3 + i * 3, draw = 'q ' + W + ' 0 0 ' + H + ' 0 0 cm /I Do Q';
            object(n, '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ' + W + ' ' + H + '] /Contents ' + (n + 1) +
                ' 0 R /Resources << /XObject << /I ' + (n + 2) + ' 0 R >> >> >>\nendobj\n');
            object(n + 1, '<< /Length ' + draw.length + ' >>\nstream\n' + draw + '\nendstream\nendobj\n');
            object(n + 2, '<< /Type /XObject /Subtype /Image /Width ' + img.pixels[0] + ' /Height ' + img.pixels[1] +
                ' /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ' + img.size + ' >>\nstream\n');
            add(img); add('\nendstream\nendobj\n');
        });
        var start = size;
        add('xref\n0 ' + offsets.length + '\n0000000000 65535 f \n' + offsets.slice(1).map(function (o) {
            return ('0000000000' + o).slice(-10) + ' 00000 n \n';
        }).join(''));
        add('trailer\n<< /Size ' + offsets.length + ' /Root 1 0 R >>\nstartxref\n' + start + '\n%%EOF');
        return new Blob(parts, {type: 'application/pdf'});
    }

    /* محتوى المعلم في الملف الكامل هو نفسه في صورته: من لا نقص جزئياً عنده يظهر غير المُدخل كاملاً */
    function forAll(teacher) {
        var subjects = data.teachers[teacher];
        return pick(subjects, whole.checked || !countExams(subjects, false));
    }

    function makeAll(isStale) {
        var pages = [], images = [];
        return fonts().then(function () {
            Object.keys(data.teachers).forEach(function (teacher) {
                paginate(blocksOf(forAll(teacher)), A4).forEach(function (page, i, all) {
                    pages.push({teacher: teacher, page: page, number: all.length > 1 ? 'صفحة ' + (i + 1) + ' من ' + all.length : ''});
                });
            });
            return pages.reduce(function (before, p, i) {
                return before.then(function () {
                    if (isStale()) return null;
                    say('جارٍ تجهيز الصفحة ' + (i + 1) + ' من ' + pages.length + '…');
                    return render(p.teacher, p.page, A4, 1.5, 'image/jpeg', p.number).then(function (b) { images.push(b); });
                });
            }, Promise.resolve());
        }).then(function () {
            return isStale() ? null : {blob: buildPdf(images), first: images[0], pages: images.length};
        });
    }

    function say(message) { byId('missingImageStatus').textContent = message; byId('missingImageStatus').hidden = !message; }

    function show(blob, name, picture) {
        file = new File([blob], name, {type: blob.type});
        if (url) URL.revokeObjectURL(url);
        if (pictureUrl) URL.revokeObjectURL(pictureUrl);
        url = URL.createObjectURL(blob); pictureUrl = URL.createObjectURL(picture);
        preview.src = pictureUrl; preview.hidden = false;
        saveBtn.disabled = webBtn.disabled = false;
        shareBtn.hidden = !(navigator.canShare && navigator.canShare({files: [file]}));
    }

    function refresh() {
        var mine = ++turn, all = current === ALL;
        var stale = function () { return mine !== turn; };
        file = null;
        saveBtn.disabled = webBtn.disabled = true;
        shareBtn.hidden = preview.hidden = byId('missingImageWeb').hidden = true;
        say(all ? 'جارٍ تجهيز الملف…' : '');
        var subjects = all ? null : pick(data.teachers[current], whole.checked);
        byId('missingImageEmpty').hidden = all || subjects.length > 0;
        if (!all && !subjects.length) return;
        var work = all ? makeAll(stale).then(function (result) {
            if (!result) return;
            var count = Object.keys(data.teachers).length;
            preview.alt = 'الصفحة الأولى من الملف';
            show(result.blob, 'نقص العلامات - كل المعلمين ' + data.date.replace(/\//g, '-') + '.pdf', result.first);
            say('الملف جاهز. عدد المعلمين: ' + count + '، وعدد الصفحات: ' + result.pages + '. هذه صفحته الأولى:');
        }) : makeImage(current, subjects).then(function (blob) {
            if (stale()) return;
            preview.alt = 'صورة العلامات الناقصة للمعلم ' + current;
            show(blob, ('نقص العلامات - ' + current).replace(/[\\/:*?"<>|]+/g, ' ') + '.png', blob);
        });
        work.catch(function (e) {
            console.error(e);
            if (!stale()) say('تعذر إنشاء الملف، أعد تحميل الصفحة وحاول مرة أخرى.');
        });
    }

    function download() {
        var a = document.createElement('a');
        a.href = url; a.download = file.name;
        document.body.appendChild(a); a.click(); a.remove();
    }

    document.addEventListener('click', function (ev) {
        var btn = ev.target.closest('[data-missing-image],[data-missing-all]');
        if (!btn) return;
        var all = btn.hasAttribute('data-missing-all');
        current = all ? ALL : btn.getAttribute('data-missing-image');
        var names = all ? Object.keys(data.teachers) : [current], wholeCount = 0;
        names.forEach(function (n) {
            /* في الملف الكامل نعدّ ما يخفيه الخيار فقط */
            if (!all || countExams(data.teachers[n], false)) wholeCount += countExams(data.teachers[n], true);
        });
        byId('missingImageTitle').textContent = all ? 'ملف النقص لكل المعلمين' : 'صورة النقص: ' + current;
        byId('missingImageSaveText').textContent = all ? 'حفظ ملف PDF' : 'حفظ الصورة';
        byId('missingImageWholeBox').hidden = !wholeCount;
        byId('missingImageWholeCount').textContent = wholeCount;
        whole.checked = !all && !countExams(data.teachers[current], false);   /* لا نقص جزئياً: نعرض غير المُدخل كاملاً */
        refresh();
        window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
    });
    modalEl.addEventListener('hidden.bs.modal', function () { turn++; });      /* يوقف تجهيز ملف أُغلقت نافذته */
    whole.addEventListener('change', refresh);
    saveBtn.addEventListener('click', function () { if (file) download(); });
    shareBtn.addEventListener('click', function () {
        if (file) navigator.share({files: [file]}).catch(function () {});
    });

    /* واتساب ويب: لا يسمح المتصفح لموقع بإرفاق ملف في تبويب آخر. الصورة تُنسخ لتُلصق، والملف يُنزَّل ليُسحب. */
    webBtn.addEventListener('click', function () {
        if (!file) return;
        var box = byId('missingImageWeb'), hint = byId('missingImageWebText');
        function dragHint() {
            download();
            hint.textContent = 'تم تنزيل الملف. انتقل إلى تبويب واتساب المفتوح، وافتح المحادثة، ثم اسحب الملف من قائمة التنزيلات في المتصفح وأفلته داخلها.';
            box.hidden = false; box.scrollIntoView({block: 'nearest'});
        }
        if (file.type !== 'image/png' || !navigator.clipboard || !window.ClipboardItem) return dragHint();
        navigator.clipboard.write([new ClipboardItem({'image/png': file})]).then(function () {
            hint.textContent = 'تم نسخ الصورة. انتقل إلى تبويب واتساب المفتوح، وافتح المحادثة، ثم اضغط Ctrl+V وأرسل.';
            box.hidden = false; box.scrollIntoView({block: 'nearest'});
        }).catch(dragHint);
    });
})();
