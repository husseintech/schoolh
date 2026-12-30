
  state.start = function (request) {
    if (state.running) return;
    state.running = true;
    state.text = state.error = state.payload = '';
    var onMessage = null;
    onPort({
      name: 'sync',
      onDisconnect: event,
      onMessage: {addListener: function (listener) { onMessage = listener; }},
      postMessage: function (m) {
        if (m.type === 'progress') state.text = m.text;
        if (m.type === 'error') { state.error = m.text; state.running = false; }
        if (m.type === 'done') { state.payload = JSON.stringify(m.data); state.running = false; }
      }
    });
    onMessage(request);
  };
})();
