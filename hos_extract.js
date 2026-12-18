// HOS 向島テニスコートの「コート予約フォーム」日別ページ（/reservation/top/court/YYYY/MM/DD）から空き状況を取り出す。
// page.evaluate で実行。戻り値: { courts:[1..14], blocks:[{s,e,free:[面],total,closed}] }
() => {
  const T = e => (e && e.textContent || '').replace(/\s+/g, ' ').trim();
  const half = s => s.replace(/[０-９]/g, d => String.fromCharCode(d.charCodeAt(0) - 0xFEE0));
  const t = [...document.querySelectorAll('table')].find(x => /コート/.test(x.textContent) && /\d{1,2}:\d\d/.test(x.textContent));
  if (!t) return null;
  let times = null;                // 列番号 → 開始時刻
  const courts = [], free = {};    // free[時刻] = [面]
  const seen = {};
  for (const row of t.rows) {
    const cells = [...row.cells].map(T);
    if (cells.some(c => /^\d{1,2}:\d\d$/.test(c))) {       // 見出し行（途中にも繰り返し出る）
      times = cells.map(c => /^\d{1,2}:\d\d$/.test(c) ? ('0' + c).slice(-5) : null);
      continue;
    }
    const m = /コート\s*([0-9０-９]+)/.exec(half(cells[0] || '')) || /コート\s*([0-9]+)/.exec(half(cells[0] || ''));
    if (!m || !times) continue;
    const court = +half(m[1]);
    if (seen[court]) continue;
    seen[court] = 1;
    courts.push(court);
    [...row.cells].forEach((cell, i) => {
      const tm = times[i];
      if (!tm) return;
      free[tm] = free[tm] || [];
      const ok = /●|○/.test(T(cell)) && !!cell.querySelector('a[href]');   // 予約リンクがある「●」だけを空きとする
      if (ok) free[tm].push(court);
    });
  }
  const hs = Object.keys(free).sort();
  const blocks = hs.map((h, i) => {
    const e = hs[i + 1] && +hs[i + 1].slice(0, 2) - +h.slice(0, 2) === 1 ? hs[i + 1] : ('0' + (+h.slice(0, 2) + 1)).slice(-2) + h.slice(2);
    return { s: h, e, free: free[h].sort((a, b) => a - b), total: courts.length, closed: 0 };
  });
  return { courts: courts.sort((a, b) => a - b), blocks };
}
