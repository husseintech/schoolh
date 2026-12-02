/* Small math typesetter with Arabic (right-to-left) notation. Source syntax is LaTeX-like. */
(function (root) {
  'use strict';
  const ALIAS = { 'كسر': 'frac', 'جذر': 'sqrt', 'نها': 'lim', 'تكامل': 'int', 'مجموع': 'sum', 'مصفوفة': 'matrix', 'محددة': 'det', 'مطلق': 'abs', 'متجه': 'vec', 'قطعة': 'overline', 'جا': 'sin', 'جتا': 'cos', 'ظا': 'tan', 'لو': 'log', 'قوس': 'paren' };
  const SYMBOLS = { times: '×', div: '÷', pm: '±', le: '≤', ge: '≥', ne: '≠', approx: '≈', equiv: '≡', pi: 'π', infty: '∞', theta: 'θ', alpha: 'α', beta: 'β', Delta: 'Δ', angle: '∠', triangle: '△', degree: '°', perp: '⊥', parallel: '∥', in: '∈', notin: '∉', subset: '⊂', cup: '∪', cap: '∩', empty: '∅', therefore: '∴', cdot: '·', to: '→', implies: '⇒', iff: '⇔' };
  const FUNCS = { sin: ['جا', 'sin'], cos: ['جتا', 'cos'], tan: ['ظا', 'tan'], cot: ['ظتا', 'cot'], sec: ['قا', 'sec'], csc: ['قتا', 'csc'], log: ['لو', 'log'], ln: ['لوهـ', 'ln'], lim: ['نهـــا', 'lim'] };
  const RTL_ARROWS = { '→': '←', '⇒': '⇐', '∠': '∠' };

  function parse(src) {
    let i = 0;
    function group() {
      while (src[i] === ' ') i++;
      if (src[i] === '{') { i++; const r = row('}'); i++; return r; }
      const a = atom(); return a ? [a] : [];
    }
    function row(end) {
      const out = [];
      while (i < src.length && !(end && src[i] === end)) {
        if (src[i] === '^' || src[i] === '_') {
          const key = src[i] === '^' ? 'sup' : 'sub'; i++;
          let base = out.pop() || { t: 'text', v: '' };
          if (base.t !== 'script' || base[key]) base = { t: 'script', base: base };
          base[key] = group(); out.push(base); continue;
        }
        const a = atom(); if (a) out.push(a);
      }
      return out;
    }
    function matrix() {
      while (src[i] === ' ') i++;
      const rows = [[[]]];
      if (src[i] !== '{') return rows;
      i++;
      while (i < src.length && src[i] !== '}') {
        const current = rows[rows.length - 1];
        if (src[i] === '&') { current.push([]); i++; continue; }
        if (src.startsWith('\\\\', i)) { rows.push([[]]); i += 2; continue; }
        if (src[i] === '^' || src[i] === '_') {
          const cell = current[current.length - 1], key = src[i] === '^' ? 'sup' : 'sub'; i++;
          const node = { t: 'script', base: cell.pop() || { t: 'text', v: '' } }; node[key] = group(); cell.push(node); continue;
        }
        const a = atom(); if (a) current[current.length - 1].push(a);
      }
      i++; return rows;
    }
    function atom() {
      const c = src[i];
      if (c === undefined) return null;
      if (/\s/.test(c)) { i++; return null; }
      if (c === '{') return { t: 'group', body: group() };
      if (c === '}') { i++; return null; }
      if (c === '\\') {
        i++;
        const m = /^([A-Za-z]+|[ء-ْ]+)/.exec(src.slice(i));
        if (!m) { const ch = src[i] || ''; i++; return { t: 'op', v: ch }; }
        i += m[0].length;
        const name = ALIAS[m[0]] || m[0];
        if (name === 'frac') return { t: 'frac', num: group(), den: group() };
        if (name === 'sqrt') {
          let index = null;
          if (src[i] === '[') { i++; index = row(']'); i++; }
          return { t: 'sqrt', index: index, body: group() };
        }
        if (name === 'abs' || name === 'paren') return { t: 'fence', open: name === 'abs' ? '|' : '(', close: name === 'abs' ? '|' : ')', body: group() };
        if (name === 'vec' || name === 'overline') return { t: 'accent', kind: name, body: group() };
        if (name === 'matrix' || name === 'det') return { t: 'matrix', kind: name, rows: matrix() };
        if (name === 'int' || name === 'sum') return { t: 'big', v: name === 'int' ? '∫' : '∑' };
        if (FUNCS[name]) return { t: 'func', v: name };
        if (SYMBOLS[name]) return { t: 'op', v: SYMBOLS[name] };
        return { t: 'text', v: m[0] };
      }
      const num = /^[0-9٠-٩]+([.,٫][0-9٠-٩]+)?/.exec(src.slice(i));
      if (num) { i += num[0].length; return { t: 'num', v: num[0] }; }
      const word = /^([ء-ْـ]+|[A-Za-z])/.exec(src.slice(i));
      if (word) { i += word[0].length; return { t: 'text', v: word[0] }; }
      i++; return { t: 'op', v: c };
    }
    return row(null);
  }

  function el(cls, text) { const n = document.createElement('span'); n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function digits(v, mode) {
    if (mode === 'ar') return v.replace(/[0-9]/g, d => String.fromCharCode(0x660 + Number(d))).replace('.', '٫');
    return v;
  }
  function renderRow(nodes, o, cls) { const s = el(cls || 'xm-row'); nodes.forEach(n => s.append(renderNode(n, o))); return s; }
  function renderNode(n, o) {
    const rtl = o.dir === 'rtl';
    if (n.t === 'num') return el('xm-num', digits(n.v, o.digits));
    if (n.t === 'text') return el(/^[A-Za-z]$/.test(n.v) ? 'xm-var' : 'xm-word', n.v);
    if (n.t === 'op') {
      let v = rtl && RTL_ARROWS[n.v] ? RTL_ARROWS[n.v] : n.v;
      if (rtl && v === ',') v = '،';
      return el(/^[=+\-×÷±≤≥≠≈<>→←⇒⇐⇔≡∈∉⊂∪∩]$/.test(v) ? 'xm-op xm-bin' : 'xm-op', v === '-' ? '−' : v);
    }
    if (n.t === 'func') return el('xm-func', FUNCS[n.v][rtl ? 0 : 1]);
    if (n.t === 'group') return renderRow(n.body, o);
    if (n.t === 'big') return el('xm-big' + (rtl ? ' xm-mirror' : ''), n.v);
    if (n.t === 'frac') { const f = el('xm-frac'); f.append(renderRow(n.num, o, 'xm-row xm-numer'), renderRow(n.den, o, 'xm-row xm-denom')); return f; }
    if (n.t === 'sqrt') {
      const s = el('xm-sqrt');
      if (n.index) s.append(renderRow(n.index, o, 'xm-row xm-index'));
      s.append(el('xm-radical' + (rtl ? ' xm-mirror' : ''), '√'), renderRow(n.body, o, 'xm-row xm-radicand')); return s;
    }
    if (n.t === 'fence') { const s = el('xm-fence'); s.append(el('xm-bracket', n.open), renderRow(n.body, o), el('xm-bracket', n.close)); return s; }
    if (n.t === 'accent') { const s = el('xm-accent xm-' + n.kind + (rtl ? ' xm-accent-rtl' : '')); s.append(renderRow(n.body, o)); return s; }
    if (n.t === 'matrix') {
      const s = el('xm-matrix xm-' + n.kind), grid = el('xm-grid');
      grid.style.gridTemplateColumns = 'repeat(' + Math.max.apply(null, n.rows.map(r => r.length)) + ',auto)';
      const width = Math.max.apply(null, n.rows.map(r => r.length));
      n.rows.forEach(r => { for (let k = 0; k < width; k++) grid.append(renderRow(r[k] || [], o, 'xm-row xm-cell')); });
      s.append(grid); return s;
    }
    if (n.t === 'script') {
      const base = n.base;
      if ((base.t === 'func' && base.v === 'lim') || base.t === 'big') {
        const s = el('xm-limits');
        s.append(renderRow(n.sup || [], o, 'xm-row xm-over'), renderNode(base, o), renderRow(n.sub || [], o, 'xm-row xm-under')); return s;
      }
      const s = el('xm-script'), stack = el('xm-stack');
      stack.append(renderRow(n.sup || [], o, 'xm-row xm-sup'), renderRow(n.sub || [], o, 'xm-row xm-sub'));
      if (!n.sup) stack.classList.add('xm-only-sub');
      if (!n.sub) stack.classList.add('xm-only-sup');
      s.append(renderNode(base, o), stack); return s;
    }
    return el('xm-op', '');
  }
  function render(source, options) {
    const o = Object.assign({ dir: 'rtl', digits: 'ar' }, options);
    const out = renderRow(parse(String(source || '')), o, 'xm-row xm-root');
    out.dir = o.dir; return out;
  }
  /* Fill every stored formula inside a container. */
  function hydrate(container) {
    container.querySelectorAll('span[data-math]').forEach(s => {
      s.classList.add('exam-math'); s.setAttribute('contenteditable', 'false');
      s.replaceChildren(render(s.getAttribute('data-math'), { dir: s.getAttribute('data-mdir') || 'rtl', digits: s.getAttribute('data-digits') || 'ar' }));
    });
  }
  root.ExamMath = { parse: parse, render: render, hydrate: hydrate };
})(window);
