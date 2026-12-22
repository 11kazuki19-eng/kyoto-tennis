"""data.json を書くまでの流れのテスト。取得部分は再現ページの抽出結果に差し替える"""
import asyncio, json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scraper"))
import os
os.environ["MODE"] = "full"          # このテストは毎回「全部を取得して公開」の流れを見る
os.environ.pop("NTFY_TOPIC", None)
import scrape
OUT = scrape.OUT
scrape.RETRY_WAIT_SEC = 0
scrape.watch.STATE = Path("/tmp/kyoto-tennis-test-state.json")
scrape.watch.STATE.unlink(missing_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.goto((HERE / "growone_mock.html").as_uri()); g_res = pg.evaluate(scrape.js_expr(scrape.GROWONE_EXTRACT))
    pg.goto((HERE / "hos_mock.html").as_uri()); h_res = pg.evaluate(scrape.js_expr(scrape.HOS_EXTRACT))
    b.close()

async def fake_growone(page, *a, **k):
    result = {}
    scrape.merge_week(result, g_res)
    scrape.trim_tail(result)
    return result
HOS_CALLS = []
async def fake_hos(page, old=None, full=True, started=None):
    # 実物と同じく、直近だけ読む回は先の日付を前回のデータから補う
    HOS_CALLS.append(full)
    days = {"2026-12-21": h_res["blocks"]}
    if full:
        days["2027-01-20"] = h_res["blocks"]
        return {"courts": h_res["courts"], "days": days, "fullUpdated": scrape.now_jst().isoformat()}
    days.update({d: b for d, b in old["days"].items() if d not in days})
    return {"courts": h_res["courts"], "days": days, "fullUpdated": old["fullUpdated"]}
async def boom(page, *a, **k):
    raise RuntimeError("テスト用の失敗")

# 「今日」を 2026-12-18 に固定
import datetime as dt
real_now = scrape.now_jst
scrape.now_jst = lambda: dt.datetime(2026, 12, 18, 21, 5, tzinfo=scrape.JST)

def at(h, m):
    scrape.now_jst = lambda: dt.datetime(2026, 12, 18, h, m, tzinfo=scrape.JST)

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

f3 = d["facilities"][3]
check(HOS_CALLS == [True], "初回は向島を全期間読む")
check(f3["fullUpdated"] == f3["updated"], "全期間を読んだ時刻を記録")

at(21, 35)
code, dh = run(fake_growone, fake_hos)
f3b = dh["facilities"][3]
check(HOS_CALLS[-1] is False, "30分後は向島を直近だけ読む")
check("2027-01-20" in f3b["days"] and f3b["fullUpdated"] == f3["fullUpdated"], "先の日付は前回の全期間データを使う")
at(23, 50)
code, dh = run(fake_growone, fake_hos)
check(HOS_CALLS[-1] is True, "約3時間たったら全期間を読み直す")
at(21, 5)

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
