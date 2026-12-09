/* زر «مشاركة PDF»: يحوّل منطقة التقرير إلى ملف PDF ويفتح نافذة المشاركة (واتساب وغيره) أو ينزّله. */
(function () {
    var HTML2PDF = 'https://cdn.jsdelivr.net/npm/html2pdf.js@0.10.2/dist/html2pdf.bundle.min.js';

    function loadLib() {
        return new Promise(function (resolve, reject) {
            if (window.html2pdf) return resolve();
            var s = document.createElement('script');
            s.src = HTML2PDF; s.onload = resolve;
            s.onerror = function () { reject(new Error('تعذر تحميل أداة إنشاء PDF')); };
            document.head.appendChild(s);
        });
    }

    function download(blob, name) {
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob); a.download = name;
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 4000);
    }

    document.addEventListener('click', function (ev) {
        var btn = ev.target.closest('[data-share-pdf]');
        if (!btn) return;
        ev.preventDefault();
        var area = document.querySelector(btn.getAttribute('data-share-pdf'));
        var name = (btn.getAttribute('data-filename') || 'report') + '.pdf';
        if (!area || btn.disabled) return;
        var original = btn.innerHTML;
        btn.disabled = true; btn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> جارٍ تجهيز الملف...';
        loadLib().then(function () {
            return window.html2pdf().set({
                margin: [8, 8, 8, 8], filename: name,
                image: {type: 'jpeg', quality: 0.95},
                html2canvas: {scale: 2, useCORS: true, scrollY: 0},
                jsPDF: {unit: 'mm', format: 'a4', orientation: 'portrait'},
                pagebreak: {mode: ['css', 'legacy'], avoid: '.xr-sec'}
            }).from(area).outputPdf('blob');
        }).then(function (blob) {
            var file = new File([blob], name, {type: 'application/pdf'});
            if (navigator.canShare && navigator.canShare({files: [file]})) {
                return navigator.share({files: [file], title: btn.getAttribute('data-title') || name}).catch(function (e) {
                    if (e && e.name === 'AbortError') return;
                    download(blob, name);
                });
            }
            download(blob, name);
            alert('تم تنزيل ملف PDF على جهازك. يمكنك إرفاقه الآن في واتساب أو البريد.');
        }).catch(function (e) {
            alert(e && e.message ? e.message : 'تعذر إنشاء ملف PDF');
        }).then(function () {
            btn.disabled = false; btn.innerHTML = original;
        });
    });
})();
