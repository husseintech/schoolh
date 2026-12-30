// يُحقن في صفحات «مزامنة الإيسكول» داخل التطبيق، ويقوم مقام إضافة Chrome بالرسائل نفسها.
// الصفحات نفسها لا تتغير، وعلى الكمبيوتر لا يعمل هذا الملف أبداً.
(function () {
  if (window.__schoolAppBridge || !window.Capacitor || !window.Capacitor.nativePromise) return;
  window.__schoolAppBridge = true;
  var version = '__VERSION__', busy = false;
  function reply(msg) {
    window.postMessage(Object.assign({source: 'schoolhh-extension'}, msg), window.location.origin);
  }
  function ready() {
    reply({type: 'ready', version: version});
    reply({type: 'progress', text: 'القراءة من الهاتف جاهزة. اضغط زر القراءة لتفتح نافذة الإيسكول.'});
  }
  window.addEventListener('message', function (event) {
    var msg = event.data;
    if (event.source !== window || !msg || msg.source !== 'schoolhh-page') return;
    if (msg.type === 'ping') ready();
    if (msg.type !== 'start' || busy) return;
    busy = true;
    var request = {mode: msg.mode || '', day: msg.day || '', options: msg.options || {}};
    window.Capacitor.nativePromise('EschoolReader', 'read', {request: JSON.stringify(request)}).then(function (result) {
      reply({type: 'done', data: JSON.parse(result.payload)});
    }).catch(function (e) {
      reply({type: 'error', text: (e && e.message) || 'لم تكتمل القراءة'});
    }).then(function () { busy = false; });
  });
  ready();
})();
