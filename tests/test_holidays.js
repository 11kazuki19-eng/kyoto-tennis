// 表示ページの祝日計算を、内閣府の「国民の祝日」一覧（2026・2027年）と照らし合わせる
// 使い方: node tests/test_holidays.js
const fs = require('fs');
const html = fs.readFileSync(__dirname + '/../docs/index.html', 'utf8');
const src = html.match(/const holCache = \{\};\n[\s\S]*?\n  \}\n(?=  function dateLabel)/)[0];
const holidaysOf = new Function(src + '; return holidaysOf;')();
const expected = {
  2026: '01-01 01-12 02-11 02-23 03-20 04-29 05-03 05-04 05-05 05-06 07-20 08-11 09-21 09-22 09-23 10-12 11-03 11-23',
  2027: '01-01 01-11 02-11 02-23 03-21 03-22 04-29 05-03 05-04 05-05 07-19 08-11 09-20 09-23 10-11 11-03 11-23',
};
let ok = true;
for (const y of [2026, 2027]) {
  const got = Object.keys(holidaysOf(y)).map(k => k.slice(5)).sort().join(' ');
  const same = got === expected[y];
  ok = ok && same;
  console.log((same ? 'OK  ' : 'NG  ') + y + (same ? '' : '\n  計算: ' + got + '\n  正解: ' + expected[y]));
}
const h = holidaysOf(2027);
console.log('2027-03-22 →', h['2027-03-22'], ' 2026-09-22 →', holidaysOf(2026)['2026-09-22']);
console.log(ok ? 'ALL OK' : 'FAILED');
process.exit(ok ? 0 : 1);
