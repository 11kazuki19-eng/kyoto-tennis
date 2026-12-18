// 京都府・市町村共同施設予約システム「施設別空き状況照会」ページから空き状況を取り出す。
// Playwright の page.evaluate で実行する（引数なし、戻り値は JSON にできるオブジェクト）。
// 戻り値: { facilities: { 施設名: { courts:[面番号...], days: { 'YYYY-MM-DD': [ {s,e,free:[面],total,closed} ] } } }, stats }
() => {
  const T = e => e ? (e.textContent || '').replace(/\s+/g, ' ').trim() : '';
  const pad = h => ('0' + h).slice(-5);
  const heads = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading]')];
  const lv = h => +(h.getAttribute('aria-level') || (/^H(\d)$/.exec(h.tagName) || [])[1]) || 0;
  const prevHead = (el, level) => {
    let r = null;
    for (const h of heads) {
      if (h.compareDocumentPosition(el) & 4) { if (lv(h) === level) r = h; } else break;
    }
    return r;
  };
  const stat = e => {
    const p = [e.getAttribute('aria-label'), e.getAttribute('title'), T(e)];
    e.querySelectorAll('img,[aria-label],[title],[alt]').forEach(x => p.push(x.getAttribute('alt'), x.getAttribute('title'), x.getAttribute('aria-label')));
    return p.filter(Boolean).join(' ').trim();
  };
  const kind = s => /休|保守|点検|不可|対象外|期間外|できません/.test(s) ? 'c' : /空|○|◯/.test(s) ? 'f' : /済|×|✕|満/.test(s) ? 'b' : 'u';
  const grid = t => {
    const g = [];
    [...t.rows].forEach((row, r) => {
      g[r] = g[r] || [];
      let c = 0;
      for (const e of row.cells) {
        while (g[r][c]) c++;
        for (let a = 0; a < (e.rowSpan || 1); a++) { g[r + a] = g[r + a] || []; for (let b = 0; b < (e.colSpan || 1); b++) g[r + a][c + b] = e; }
        c += e.colSpan || 1;
      }
    });
    return g;
  };
  // 表示開始日から年を決める（12月→1月の年またぎ対応）
  let Y = new Date().getFullYear(), M = new Date().getMonth() + 1;
  document.querySelectorAll('input').forEach(i => {
    const m = /^(\d{4})-(\d\d)-\d\d$/.exec(i.value || '');
    if (m) { Y = +m[1]; M = +m[2]; }
  });
  const ym = document.querySelector('input[name=optYear]'), mm0 = document.querySelector('input[name=optMonth]');
  if (ym && mm0 && +ym.value) { Y = +ym.value; M = +mm0.value; }

  const stats = { tables: 0, read: 0, kinds: {}, unknown: [] };
  // raw[施設][date][hour] = {cells:{面:cell}, ...}
  const raw = {}, order = [];
  let uid = 0;
  const tables = [...document.querySelectorAll('table')];
  stats.tables = tables.length;
  const vis = tables.filter(t => t.offsetWidth || t.offsetHeight || t.getClientRects().length);
  (vis.length ? vis : tables).forEach((t, ti) => {
    const g = grid(t);
    let hd = -1; const cols = [];
    for (let r = 0; r < g.length && hd < 0; r++) {
      for (let c = 1; c < g[r].length; c++) {
        const m = /(\d{1,2})月\s*(\d{1,2})日/.exec(T(g[r][c]));
        if (m) {
          hd = r;
          const mo = +m[1], y = Y + (mo < M - 6 ? 1 : 0);
          cols[c] = y + '-' + ('0' + mo).slice(-2) + '-' + ('0' + m[2]).slice(-2);
        }
      }
    }
    if (hd < 0) return;
    stats.read++;
    const fh = prevHead(t, 3);
    let ch = prevHead(t, 4);
    if (fh && ch && !(fh.compareDocumentPosition(ch) & 4)) ch = null;
    const fac = T(fh).replace(/^京都[府市]\s*/, '') || '施設';
    const cn = T(ch), mm = /[0-9０-９]+/.exec(cn);
    const court = mm ? +mm[0].replace(/[０-９]/g, d => d.charCodeAt(0) - 0xFF10) : 'T' + ti;
    if (!raw[fac]) { raw[fac] = { courts: [], days: {} }; order.push(fac); }
    if (!raw[fac].courts.includes(court)) raw[fac].courts.push(court);
    for (let r = hd + 1; r < g.length; r++) {
      if (!g[r] || !g[r][0]) continue;
      const tm = /(\d{1,2}):(\d\d)(?:\D+(\d{1,2}):(\d\d))?/.exec(T(g[r][0]));
      if (!tm) continue;
      const h = pad(tm[1] + ':' + tm[2]), he = tm[3] ? pad(tm[3] + ':' + tm[4]) : null;
      for (let c = 1; c < g[r].length; c++) {
        const date = cols[c], e = g[r][c];
        if (!date || !e || e === g[r][0]) continue;
        const s = stat(e), k = kind(s);
        stats.kinds[s.slice(0, 16) || '(空欄)'] = (stats.kinds[s.slice(0, 16) || '(空欄)'] || 0) + 1;
        if (k === 'u' && stats.unknown.length < 3) stats.unknown.push(e.outerHTML.slice(0, 200));
        const d = raw[fac].days[date] = raw[fac].days[date] || {};
        const slot = d[h] = d[h] || { e: he, cells: {} };
        if (!slot.e && he) slot.e = he;
        if (!(court in slot.cells)) slot.cells[court] = { id: e.__akm = e.__akm || ++uid, k };
      }
    }
  });

  // 予約枠（rowspan のセル）が同じ時間をまとめて、施設ごと・日ごとの枠の一覧にする
  const facilities = {};
  for (const fac of order) {
    const F = raw[fac], out = { courts: F.courts.sort((a, b) => a - b), days: {} };
    for (const [date, hours] of Object.entries(F.days)) {
      const hs = Object.keys(hours).sort();
      const sig = h => F.courts.map(c => hours[h].cells[c] ? hours[h].cells[c].id : '-').join(',');
      const blocks = [];
      hs.forEach((h, i) => {
        const end = hours[h].e || hs[i + 1] || pad((+h.slice(0, 2) + 1) + ':' + h.slice(3));
        const last = blocks[blocks.length - 1];
        if (last && last.sig === sig(h) && last.e === h) { last.e = end; return; }
        const cells = hours[h].cells;
        const free = [], closed = [];
        let total = 0;
        for (const c of F.courts) {
          const x = cells[c];
          if (!x) continue;
          if (x.k === 'c') { closed.push(c); continue; }
          total++;
          if (x.k === 'f') free.push(c);
        }
        blocks.push({ s: h, e: end, free, total, closed: closed.length, sig: sig(h) });
      });
      out.days[date] = blocks.map(({ sig, ...b }) => b);
    }
    facilities[fac] = out;
  }
  return { facilities, stats };
}
