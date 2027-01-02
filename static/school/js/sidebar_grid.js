(function () {
    var sidebar = document.getElementById('sidebar');
    var nav = document.getElementById('sidebarNav');
    if (!sidebar || !nav) return;
    // The server already rendered only the links this user may open; this only regroups them.
    var links = Array.prototype.slice.call(nav.querySelectorAll('a.nav-link'));
    if (links.length <= 10) return;

    function el(tag, cls, text) {
        var node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text) node.textContent = text;
        return node;
    }
    function label(a) {
        return Array.prototype.filter.call(a.childNodes, function (n) { return n.nodeType === 3; })
            .map(function (n) { return n.textContent; }).join(' ').replace(/\s+/g, ' ').trim();
    }
    function norm(s) { return s.replace(/[أإآ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي').toLowerCase(); }

    var cats = [
        {id: 'students', name: 'الطلاب', icon: 'bi-people-fill', fg: '#1d4ed8', bg: '#e8efff',
         items: ['جميع الطلاب', 'إضافة طالب', 'الملاحظات', 'مستويات الطلاب', 'الإنذارات واستدعاء أولياء الأمور', 'غياب الطلاب', 'تأخيرات الطلاب', 'شهادات التقدير', 'ترشيح المتفوقين', 'المسح الصحي والاجتماعي']},
        {id: 'teachers', name: 'المعلمون', icon: 'bi-person-workspace', fg: '#047857', bg: '#e3f6ee',
         items: ['جميع المعلمين', 'الامتحانات الإلكترونية', 'إضافة معلم', 'بطاقات المعلمين', 'دفتر الحضور والغياب', 'دفتر المتابعة', 'متابعة المعلمين', 'مربو الصفوف', 'الجدول اليومي للمعلمين', 'اجتماعات المعلمين', 'خطط المعلمين', 'اللجنة الاجتماعية']},
        {id: 'study', name: 'الدراسة والاختبارات', icon: 'bi-book-fill', fg: '#6d28d9', bg: '#f0eaff',
         items: ['الصفوف الدراسية', 'المواد الدراسية', 'كتابة الاختبارات', 'تحليل الامتحانات', 'التعلم المفتوح', 'إدارة مساعد المنهاج', 'مساعد المنهاج', 'تقارير التعليم المساند', 'دوام المعلمين المساندين', 'إدارة المعلمين المساندين', 'التعليم المساند', 'تسجيل دوام المعلم', 'لوحة التعليم المساند', 'مواعيد الزيارات']},
        {id: 'admin', name: 'الإدارة', icon: 'bi-building-gear', fg: '#9a5b00', bg: '#fdf1da',
         items: ['التقارير', 'الإعلانات', 'الأجندة اليومية', 'أذونات المغادرة', 'زيارات المشرفين', 'الزيارات الإشرافية', 'برنامج الزيارات', 'الزيارات التبادلية', 'تسجيل زيارة إلى مدرسة أخرى', 'استوديو الإعلانات المدرسية', 'ملف الإذاعة المدرسية', 'ملف الصحة المدرسية']},
        {id: 'marks', name: 'العلامات', icon: 'bi-mortarboard-fill', fg: '#0369a1', bg: '#e0f2fe',
         items: ['لوحة العلامات', 'سجل علامات الصفوف', 'مزامنة العلامات من الإيسكول', 'العلامات غير المدخلة', 'متابعة إدخال المعلمين', 'الجدول المدرسي', 'شهادات الطلاب', 'تدقيق تقديرات الصفوف 1-4', 'الأوائل وتوحيد الفنون والبدنية', 'الترشيح لشهادات التقدير', 'مزامنة الإيسكول', 'دفتر العلامات']},
        {id: 'records', name: 'السجلات والسكرتير', icon: 'bi-folder2-open', fg: '#0f6b75', bg: '#e1f3f5',
         items: ['جميع السجلات', 'سجل المكتبة', 'سجل مختبر العلوم', 'سجل مختبر الحاسوب', 'الوارد', 'الصادر', 'لا مانع', 'الآذنة والمتابعة']},
        {id: 'msg', name: 'الرسائل والإشعارات', icon: 'bi-chat-left-text-fill', fg: '#be123c', bg: '#fde8ed',
         items: ['صندوق الوارد', 'إرسال رسالة', 'الرسائل المرسلة', 'تقرير الرسائل', 'الإشعارات', 'إرسال إشعار', 'إحصاءات التطبيق']},
        {id: 'settings', name: 'الإعدادات', icon: 'bi-sliders', fg: '#334155', bg: '#e9eef5', items: []}
    ];
    var byName = {};
    cats.forEach(function (c) { c.links = []; c.items.forEach(function (n) { byName[n] = c; }); });
    var settings = cats[cats.length - 1];
    var fixed = ['الصفحة الرئيسية', 'لوحة التحكم'];
    var account = ['حسابي', 'تسجيل خروج'];
    var top = [], bottom = [], all = {};
    links.forEach(function (a) {
        var name = label(a);
        all[name] = a;
        if (fixed.indexOf(name) > -1) top.push(a);
        else if (account.indexOf(name) > -1) bottom.push(a);
        else (byName[name] || settings).links.push(a);
    });
    cats = cats.filter(function (c) { return c.links.length; });

    function catOf(a) { return cats.filter(function (c) { return c.links.indexOf(a) > -1; })[0] || settings; }
    function icon(a, c) {
        var box = el('span', 'sg-ico');
        box.style.background = c.bg; box.style.color = c.fg;
        var i = a.querySelector('i');
        box.appendChild(i ? i.cloneNode(true) : el('i', 'bi ' + c.icon));
        return box;
    }
    function row(a) {
        var r = el('a', 'sg-row');
        r.href = a.getAttribute('href');
        if (a.classList.contains('active')) r.classList.add('active');
        if (a.classList.contains('sidebar-logout')) r.classList.add('sg-out');
        r.appendChild(icon(a, catOf(a)));
        r.appendChild(el('span', '', label(a)));
        var badge = a.querySelector('.badge');
        if (badge) r.appendChild(badge.cloneNode(true));
        return r;
    }
    function list(items) { var d = el('div', 'sg-list'); items.forEach(function (a) { d.appendChild(row(a)); }); return d; }

    var root = el('div', 'sg-root');
    var search = el('input', 'sg-search');
    search.type = 'search';
    search.placeholder = 'ابحث: غياب، علامات، رسالة...';
    search.setAttribute('aria-label', 'البحث في القائمة');
    var results = el('div', 'sg-list'); results.hidden = true;
    var home = el('div', 'sg-list');
    var panel = el('div', 'sg-panel'); panel.hidden = true;
    root.append(search, results, home, panel);

    home.appendChild(list(top));
    // Personal shortcuts: chosen by the user, remembered per account on this device.
    var MAX_FAVS = 8;
    var favKey = 'schoolh_menu_favs_' + (sidebar.getAttribute('data-user') || '');
    var defaults = ['غياب الطلاب', 'دفتر العلامات', 'إرسال رسالة', 'الإعلانات', 'دفتر الحضور والغياب', 'دفتر المتابعة', 'كتابة الاختبارات', 'صندوق الوارد', 'جميع الطلاب']
        .filter(function (n) { return all[n]; }).slice(0, 4);
    function loadFavs() {
        try {
            var saved = JSON.parse(localStorage.getItem(favKey));
            if (Array.isArray(saved)) return saved.filter(function (n) { return Object.prototype.hasOwnProperty.call(all, n); }).slice(0, MAX_FAVS);
        } catch (e) {}
        return defaults.slice();
    }
    var favHead = el('div', 'sg-favhead');
    var editBtn = el('button', 'sg-edit', 'تعديل');
    editBtn.type = 'button';
    editBtn.setAttribute('aria-label', 'تعديل قائمة الأكثر استخداماً');
    favHead.append(el('div', 'sg-title', 'الأكثر استخداماً'), editBtn);
    var strip = el('div', 'sg-favs');
    home.append(favHead, strip);
    function drawFavs() {
        var favs = loadFavs();
        strip.textContent = '';
        strip.classList.toggle('sg-none', !favs.length);
        if (!favs.length) strip.appendChild(el('div', 'sg-empty', 'اضغط «تعديل» لإضافة اختصاراتك'));
        favs.forEach(function (n) {
            var f = el('a', 'sg-fav'); f.href = all[n].getAttribute('href');
            f.append(icon(all[n], catOf(all[n])), el('span', '', n));
            strip.appendChild(f);
        });
        drawHomeFavs(favs);
    }
    // The same personal shortcuts, shown at the top of the home page when it has a slot for them.
    function drawHomeFavs(favs) {
        var slot = document.querySelector('[data-home-favs]');
        if (!slot) return;
        slot.textContent = '';
        var wrap = slot.closest('[data-home-favs-wrap]');
        if (wrap) wrap.classList.add('hf-ready');
        if (!favs.length) { slot.appendChild(el('div', 'hf-empty', 'اضغط «تعديل» لاختيار الأقسام التي تستخدمها كثيراً')); return; }
        favs.forEach(function (n) {
            var f = el('a', 'hf-item'); f.href = all[n].getAttribute('href');
            f.append(icon(all[n], catOf(all[n])), el('span', '', n));
            slot.appendChild(f);
        });
    }
    home.appendChild(el('div', 'sg-title', 'الأقسام'));
    var grid = el('div', 'sg-grid');
    home.appendChild(grid);
    home.appendChild(list(bottom));

    var wide = window.matchMedia('(min-width: 768px)');
    var fly = el('div', 'sg-fly'); fly.hidden = true; fly.setAttribute('dir', 'rtl');
    document.body.appendChild(fly);
    function closeCat() {
        panel.hidden = true; panel.textContent = ''; fly.hidden = true; fly.textContent = '';
        home.hidden = !!search.value.trim();
        grid.querySelectorAll('.sg-sel').forEach(function (t) { t.classList.remove('sg-sel'); });
    }
    function openEditor() {
        closeCat();
        var chosen = loadFavs();
        var target = wide.matches ? fly : panel;
        var head = el('div', 'sg-head');
        var cancel = el('button', 'sg-back', 'إلغاء');
        cancel.type = 'button';
        cancel.addEventListener('click', function () { closeCat(); editBtn.focus(); });
        head.append(el('h2', '', 'اختر اختصاراتك'), cancel);
        var count = el('div', 'sg-count');
        count.setAttribute('aria-live', 'polite');
        var actions = el('div', 'sg-actions');
        var save = el('button', 'sg-save', 'حفظ'); save.type = 'button';
        var reset = el('button', 'sg-back', 'الافتراضي'); reset.type = 'button';
        actions.append(save, reset);
        var body = el('div', 'sg-list');
        var boxes = [];
        function refresh() {
            count.textContent = 'المختار: ' + chosen.length + ' من ' + MAX_FAVS;
            boxes.forEach(function (b) {
                var at = chosen.indexOf(b.name);
                b.row.setAttribute('aria-pressed', at > -1 ? 'true' : 'false');
                b.mark.textContent = at > -1 ? String(at + 1) : '+';
                b.row.disabled = at < 0 && chosen.length >= MAX_FAVS;
            });
        }
        cats.forEach(function (c) {
            body.appendChild(el('div', 'sg-group', c.name));
            c.links.forEach(function (a) {
                var name = label(a);
                var r = el('button', 'sg-row sg-pick'); r.type = 'button';
                var mark = el('span', 'sg-mark');
                r.append(icon(a, c), el('span', '', name), mark);
                r.addEventListener('click', function () {
                    var at = chosen.indexOf(name);
                    if (at > -1) chosen.splice(at, 1); else if (chosen.length < MAX_FAVS) chosen.push(name);
                    refresh();
                });
                boxes.push({name: name, row: r, mark: mark});
                body.appendChild(r);
            });
        });
        function done() { drawFavs(); closeCat(); editBtn.focus(); }
        save.addEventListener('click', function () {
            try { localStorage.setItem(favKey, JSON.stringify(chosen)); }
            catch (e) { count.textContent = 'تعذّر الحفظ على هذا المتصفح'; return; }
            done();
        });
        reset.addEventListener('click', function () {
            try { localStorage.removeItem(favKey); } catch (e) {}
            done();
        });
        var top = el('div', 'sg-top');
        top.append(head, count, actions);
        target.append(top, body);
        target.hidden = false;
        if (!wide.matches) { home.hidden = true; nav.scrollTop = 0; }
        cancel.focus();
        refresh();
    }
    editBtn.addEventListener('click', function (e) { e.stopPropagation(); openEditor(); });
    document.querySelectorAll('[data-home-favs-edit]').forEach(function (b) {
        b.addEventListener('click', function (e) {
            e.stopPropagation();
            if (!wide.matches) { var opener = document.querySelector('[data-sidebar-open]'); if (opener) opener.click(); }
            openEditor();
        });
    });
    drawFavs();
    function openCat(c, tile) {
        closeCat();
        var target = wide.matches ? fly : panel;
        var head = el('div', 'sg-head');
        var back = el('button', 'sg-back', wide.matches ? 'إغلاق' : 'رجوع');
        back.type = 'button'; back.addEventListener('click', function () { closeCat(); tile.focus(); });
        head.append(el('h2', '', c.name), back);
        var body = list(c.links);
        body.style.marginTop = '10px';
        target.append(head, body);
        target.hidden = false;
        tile.classList.add('sg-sel');
        if (!wide.matches) { home.hidden = true; nav.scrollTop = 0; }
        back.focus();
    }
    var tiles = {};
    cats.forEach(function (c) {
        var t = el('button', 'sg-tile'); t.type = 'button';
        var box = el('span', 'sg-ico'); box.style.background = c.bg; box.style.color = c.fg;
        box.appendChild(el('i', 'bi ' + c.icon));
        t.append(box, el('b', '', c.name), el('small', '', 'عدد الصفحات: ' + c.links.length));
        t.addEventListener('click', function () { openCat(c, t); });
        tiles[c.id] = t; grid.appendChild(t);
    });
    search.addEventListener('input', function () {
        var q = norm(search.value.trim());
        closeCat();
        results.textContent = ''; results.hidden = !q; home.hidden = !!q;
        if (!q) return;
        var found = links.filter(function (a) { return norm(label(a)).indexOf(q) > -1; });
        found.forEach(function (a) { results.appendChild(row(a)); });
        if (!found.length) results.appendChild(el('div', 'sg-empty', 'لا توجد نتيجة مطابقة'));
    });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeCat(); });
    document.addEventListener('click', function (e) {
        if (!fly.hidden && !fly.contains(e.target) && !sidebar.contains(e.target)) closeCat();
    });
    wide.addEventListener && wide.addEventListener('change', closeCat);

    nav.appendChild(root);
    sidebar.classList.add('sg-on');

    // Bottom bar on phones.
    var opener = document.querySelector('[data-sidebar-open]');
    var bar = el('nav', 'sg-bar'); bar.setAttribute('aria-label', 'التنقل السريع'); bar.setAttribute('dir', 'rtl');
    function barLink(name, text, ic) {
        var src = all[name]; if (!src) return;
        var a = el('a', src.classList.contains('active') ? 'active' : ''); a.href = src.getAttribute('href');
        a.append(el('i', 'bi ' + ic), el('span', '', text));
        var badge = src.querySelector('.badge'); if (badge) a.appendChild(badge.cloneNode(true));
        bar.appendChild(a);
    }
    function barButton(text, ic, catId) {
        if (!opener || (catId && !tiles[catId])) return;
        var b = el('button'); b.type = 'button';
        b.append(el('i', 'bi ' + ic), el('span', '', text));
        b.addEventListener('click', function (e) {
            e.stopPropagation();
            search.value = ''; results.hidden = true; closeCat();
            opener.click();
            if (catId) tiles[catId].click();
        });
        bar.appendChild(b);
    }
    barLink(all['لوحة التحكم'] ? 'لوحة التحكم' : 'الصفحة الرئيسية', 'الرئيسية', 'bi-house-door-fill');
    barButton('الطلاب', 'bi-people-fill', 'students');
    barLink('صندوق الوارد', 'الرسائل', 'bi-envelope-fill');
    barLink('الإشعارات', 'الإشعارات', 'bi-bell-fill');
    barButton('القائمة', 'bi-grid-fill');
    document.body.appendChild(bar);
    document.body.classList.add('sg-has-bar');
})();
