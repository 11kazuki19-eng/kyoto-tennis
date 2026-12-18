"""data.json を書くまでの流れのテスト。取得部分は再現ページの抽出結果に差し替える"""
import asyncio, json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scraper"))
import scrape
OUT = scrape.OUT
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.goto((HERE / "growone_mock.html").as_uri()); g_res = pg.evaluate(scrape.js_expr(scrape.GROWONE_EXTRACT))
    pg.goto((HERE / "hos_mock.html").as_uri()); h_res = pg.evaluate(scrape.js_expr(scrape.HOS_EXTRACT))
    b.close()

async def fake_growone(page):
    result = {}
    scrape.merge_week(result, g_res)
    scrape.trim_tail(result)
    return result
async def fake_hos(page):
    return {"courts": h_res["courts"], "days": {"2026-12-21": h_res["blocks"], "2026-12-22": h_res["blocks"]}}
async def boom(page):
    raise RuntimeError("テスト用の失敗")

# 「今日」を 2026-12-18 に固定
import datetime as dt
real_now = scrape.now_jst
scrape.now_jst = lambda: dt.datetime(2026, 12, 18, 21, 5, tzinfo=scrape.JST)

def run(g, h):
    scrape.scrape_growone, scrape.scrape_hos = g, h
    try:
        asyncio.run(scrape.main()); code = 0
    except SystemExit as e:
        code = e.code
    return code, json.loads(OUT.read_text(encoding="utf-8"))

ok = True
def check(c, m):
    global ok; print(("OK  " if c else "NG  ") + m); ok &= bool(c)

if OUT.exists(): OUT.unlink()
code, d = run(fake_growone, fake_hos)
check(code == 0, "1回目: 成功")
check([f["id"] for f in d["facilities"]] == ["takaragaike", "okazaki", "saiin", "mukaijima"], "施設の並び")
check(all(f["ok"] for f in d["facilities"]), "全施設 ok")
check(d["facilities"][0]["days"]["2026-12-19"][-1]["free"] == [1, 2, 4], "宝が池 12/19 18-21")

code, d2 = run(boom, fake_hos)
check(code == 0, "2回目（予約システムだけ失敗）: 終了コード0")
f0 = d2["facilities"][0]
check(f0["ok"] is False and f0["days"] == d["facilities"][0]["days"], "失敗した施設は前回のデータを残す")
check(any("予約システム" in e for e in d2["errors"]), "エラーを記録")

code, d3 = run(boom, boom)
check(code == 1, "全部失敗: 終了コード1")
check(d3["facilities"][3]["days"], "全部失敗でも前回データは残る")
scrape.now_jst = real_now
OUT.unlink(missing_ok=True)
print("ALL OK" if ok else "FAILED"); sys.exit(0 if ok else 1)
