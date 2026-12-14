(function () {
  'use strict';
  var A = window.anime; if (!A) return;
  var animate = A.animate, stagger = A.stagger;
  var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  var pre = document.getElementById('out'); if (!pre) return;
  var wrap = document.createElement('details'); wrap.className = 'raw';
  wrap.innerHTML = '<summary>Raw output</summary>'; pre.parentNode.insertBefore(wrap, pre); wrap.appendChild(pre);
  var gate = document.createElement('div'); gate.id = 'gate'; gate.setAttribute('aria-hidden', 'true'); wrap.parentNode.insertBefore(gate, wrap);
  var ICON = { ok: '✓', WARN: '!', FAIL: '✕' };
  function esc(s) { return s.replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function ratio(d) {
    var m = d.match(/\(([+-]?[\d.]+)%, limit \+?([\d.]+)%\)/) || d.match(/drop ([\d.]+), limit ([\d.]+)/) || d.match(/\(limit ([\d.]+)\)/) && null || d.match(/^([\d.]+) \(limit ([\d.]+)\)/);
    if (!m) return null; var v = Math.abs(parseFloat(m[1])), l = parseFloat(m[2]); return l ? v / l : null;
  }
  var token = 0;
  function render() {
    var t = ++token, lines = pre.textContent.split('\n').filter(Boolean), rows = [], verdict = '';
    lines.forEach(function (l) {
      if (l.indexOf('decision:') === 0) { verdict = l.slice(9).trim(); return; }
      var m = l.match(/^(ok|WARN|FAIL)\s+([^:]+):\s*(.*)$/); if (m) rows.push({ s: m[1], n: m[2], d: m[3] });
    });
    var html = rows.map(function (r) {
      var q = ratio(r.d);
      return '<div class="gt-row gt-' + r.s + '"><span class="gt-ic">' + ICON[r.s] + '</span><div class="gt-name"><b>' + esc(r.n) + '</b><small>' + esc(r.d.length > 70 ? r.d.slice(0, 70) + '...' : r.d) + '</small></div>' +
        (q === null ? '<span class="gt-none">pass or fail</span>' : '<div class="gt-bar"><i data-w="' + Math.min(1.4, q) / 1.4 * 100 + '"></i><u></u></div>') + '</div>';
    }).join('');
    var key = verdict === 'promote' ? 'promote' : verdict === 'hold' ? 'hold' : 'rollback';
    var why = { promote: 'every check passed', hold: 'a person looks before it ships', rollback: 'a limit was broken' }[key];
    gate.innerHTML = html + '<div class="gt-verdict"><span class="gt-stamp gt-' + key + '">' + esc(verdict || '') + '</span><span class="sub">' + why + '</span></div>';
    var rs = gate.querySelectorAll('.gt-row'), bars = gate.querySelectorAll('.gt-bar i'), st = gate.querySelector('.gt-stamp');
    if (reduce) { bars.forEach(function (b) { b.style.width = b.dataset.w + '%'; }); return; }
    animate(rs, { opacity: [0, 1], translateX: [-26, 0], duration: 500, delay: stagger(110), ease: 'outExpo' });
    animate(bars, { width: function (el) { return ['0%', el.dataset.w + '%']; }, duration: 900, delay: stagger(110, { start: 250 }), ease: 'outExpo' });
    animate(st, { scale: [3, 1], opacity: [0, 1], rotate: [key === 'promote' ? -8 : 8, 0], duration: 600, delay: rows.length * 110 + 300, ease: 'outBack' });
    if (key !== 'promote') animate(gate, { translateX: [0, -7, 7, -5, 5, 0], duration: 400, delay: rows.length * 110 + 650, ease: 'outQuad' });
    void t;
  }
  new MutationObserver(render).observe(pre, { childList: true, characterData: true, subtree: true });
  render();
  if (reduce) return;
  var sp = A.splitText('h1', { words: true });
  animate(sp.words, { opacity: [0, 1], translateY: [26, 0], filter: ['blur(8px)', 'blur(0px)'], duration: 900, delay: stagger(110), ease: 'outExpo' });
})();
