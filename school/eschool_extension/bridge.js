// يصل صفحة المزامنة في schoolhh بالإضافة
const reply = (msg) => window.postMessage({source: 'schoolhh-extension', ...msg}, window.location.origin);

window.addEventListener('message', (event) => {
  const msg = event.data;
  if (event.source !== window || !msg || msg.source !== 'schoolhh-page') return;
  if (msg.type === 'ping') reply({type: 'ready', version: chrome.runtime.getManifest().version});
  if (msg.type === 'start') {
    let port;
    try {
      port = chrome.runtime.connect({name: 'sync'});
    } catch (e) {   // الإضافة حُدّثت والصفحة ما زالت مفتوحة على النسخة السابقة
      reply({type: 'error', text: 'حُدّثت الإضافة: حدّث هذه الصفحة (F5) ثم اضغط القراءة مرة أخرى.'});
      return;
    }
    let finished = false;
    port.onMessage.addListener((m) => {
      if (m.type === 'done' || m.type === 'error') finished = true;
      reply(m);
    });
    port.onDisconnect.addListener(() => {
      if (!finished) reply({type: 'error', text: 'توقفت الإضافة قبل إكمال القراءة، حاول مرة أخرى.'});
    });
    port.postMessage({type: 'start', mode: msg.mode || '', day: msg.day || '', options: msg.options || {}});
  }
});

try { reply({type: 'ready', version: chrome.runtime.getManifest().version}); } catch (e) { /* الإضافة حُدّثت والصفحة قديمة */ }
