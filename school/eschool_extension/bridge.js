// يصل صفحة المزامنة في schoolhh بالإضافة
const reply = (msg) => window.postMessage({source: 'schoolhh-extension', ...msg}, window.location.origin);

window.addEventListener('message', (event) => {
  const msg = event.data;
  if (event.source !== window || !msg || msg.source !== 'schoolhh-page') return;
  if (msg.type === 'ping') reply({type: 'ready'});
  if (msg.type === 'start') {
    const port = chrome.runtime.connect({name: 'sync'});
    let finished = false;
    port.onMessage.addListener((m) => {
      if (m.type === 'done' || m.type === 'error') finished = true;
      reply(m);
    });
    port.onDisconnect.addListener(() => {
      if (!finished) reply({type: 'error', text: 'توقفت الإضافة قبل إكمال القراءة، حاول مرة أخرى.'});
    });
    port.postMessage({type: 'start', mode: msg.mode || '', day: msg.day || ''});
  }
});

reply({type: 'ready'});
