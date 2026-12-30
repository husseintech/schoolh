// يشغّل background.js الخاص بالإضافة كما هو داخل صفحة الإيسكول المفتوحة في التطبيق:
// بدل تبويبات Chrome توجد صفحة واحدة، فتُنفَّذ خطوات القراءة فيها مباشرة.
(function () {
  if (window.__schoolReader) return;
  var state = window.__schoolReader = {text: '', error: '', payload: '', running: false};
  var onPort = null;
  var event = {addListener: function () {}, removeListener: function () {}};
  var chrome = {
    tabs: {
      onUpdated: event,
      get: function () { return Promise.resolve({status: 'complete'}); },
      create: function () { return Promise.resolve({id: 1}); },
      update: function () { return Promise.resolve(); },
      remove: function () { return Promise.resolve(); }
    },
    scripting: {
      executeScript: function (job) {
        return Promise.resolve(job.func.apply(null, job.args)).then(function (result) { return [{result: result}]; });
      }
    },
    runtime: {onConnect: {addListener: function (listener) { onPort = listener; }}}
  };
