(function () {
    'use strict';
    var MAX_SIDE = 1800;
    var LARGE = 1.2 * 1024 * 1024;

    function shrink(file) {
        return new Promise(function (resolve) {
            if (!file || file.type.indexOf('image/') !== 0 || file.size <= LARGE) { resolve(file); return; }
            var url = URL.createObjectURL(file);
            var img = new Image();
            img.onload = function () {
                var scale = Math.min(1, MAX_SIDE / Math.max(img.width, img.height));
                var canvas = document.createElement('canvas');
                canvas.width = Math.round(img.width * scale);
                canvas.height = Math.round(img.height * scale);
                var ctx = canvas.getContext('2d');
                ctx.fillStyle = '#fff';
                ctx.fillRect(0, 0, canvas.width, canvas.height);
                ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
                URL.revokeObjectURL(url);
                canvas.toBlob(function (blob) {
                    if (!blob || blob.size >= file.size) { resolve(file); return; }
                    var name = (file.name || 'solution').replace(/\.[^.]+$/, '') + '.jpg';
                    resolve(new File([blob], name, { type: 'image/jpeg' }));
                }, 'image/jpeg', 0.8);
            };
            img.onerror = function () { URL.revokeObjectURL(url); resolve(file); };
            img.src = url;
        });
    }

    document.querySelectorAll('input[type="file"][data-shrink]').forEach(function (input) {
        input.addEventListener('change', function () {
            var file = input.files && input.files[0];
            var label = input.parentElement.querySelector('[data-file-name]');
            if (!file) { if (label) label.textContent = ''; return; }
            shrink(file).then(function (result) {
                if (result !== file && window.DataTransfer) {
                    var transfer = new DataTransfer();
                    transfer.items.add(result);
                    input.files = transfer.files;
                }
                if (label) label.textContent = 'الملف المختار: ' + result.name + ' (' + Math.max(1, Math.round(result.size / 1024)) + ' ك.ب)';
            });
        });
    });

    document.querySelectorAll('form[data-confirm]').forEach(function (form) {
        form.addEventListener('submit', function (event) {
            if (!window.confirm(form.getAttribute('data-confirm'))) event.preventDefault();
        });
    });
})();

(function () {
    var btn = document.getElementById('cl-quiz-check');
    if (!btn) { return; }
    btn.addEventListener('click', function () {
        var total = 0, ok = 0;
        document.querySelectorAll('#cl-quiz [data-q]').forEach(function (box) {
            total += 1;
            var picked = box.querySelector('input:checked');
            var out = box.querySelector('[data-result]');
            if (!picked) { out.textContent = 'اختر إجابة.'; out.style.color = '#b45309'; return; }
            if (picked.value === box.getAttribute('data-correct')) {
                ok += 1; out.textContent = 'إجابة صحيحة. ' + (box.getAttribute('data-expl') || ''); out.style.color = '#15803d';
            } else {
                out.textContent = 'حاول مرة أخرى. ' + (box.getAttribute('data-expl') || ''); out.style.color = '#b91c1c';
            }
        });
        document.getElementById('cl-quiz-score').textContent = ok + ' من ' + total;
    });
})();
