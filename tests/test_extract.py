"""抽出処理のテスト（再現ページで実行）"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scraper"))
import scrape
G = scrape.js_expr(scrape.GROWONE_EXTRACT); H = scrape.js_expr(scrape.HOS_EXTRACT)
ok = True
def check(cond, msg):
    global ok
    print(("OK  " if cond else "NG  ") + msg); ok &= bool(cond)
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page()
    for name in ["growone_mock.html", "growone_mock2.html"]:
        pg.goto((HERE / name).as_uri())
        r = pg.evaluate(G)
        f = r["facilities"]
        check(list(f) == ["宝が池公園", "岡崎公園", "西院公園"], f"{name}: 施設名 {list(f)}")
        check([len(f[k]["courts"]) for k in f] == [5, 2, 16], f"{name}: 面数 {[len(f[k]['courts']) for k in f]}")
        tk = f["宝が池公園"]["days"]["2026-12-19"]
        check([(b["s"], b["e"]) for b in tk] == [("08:00","10:00"),("10:00","12:00"),("12:00","14:00"),("14:00","16:00"),("16:00","18:00"),("18:00","21:00")], f"{name}: 宝が池12/19の枠")
        check(tk[-1]["free"] == [1, 2, 4] and tk[-1]["total"] == 5, f"{name}: 宝が池12/19 18-21 空き {tk[-1]['free']}")
        check(len(f["宝が池公園"]["days"]["2026-12-18"]) == 13, f"{name}: 当日は1時間枠 ×13")
        sa = f["西院公園"]["days"]["2026-12-22"][0]
        check(sa["total"] == 13 and sa["closed"] == 3, f"{name}: 西院12/22 休館3面を除く {sa['total']}/{sa['closed']}")
        check(not r["stats"]["unknown"], f"{name}: 判別不能なし")
    pg.goto((HERE / "hos_mock.html").as_uri())
    h = pg.evaluate(H)
    check(h["courts"] == list(range(1, 15)), f"HOS: 面 {h['courts']}")
    check([x["s"] for x in h["blocks"]] == ["09:00","10:00","11:00","12:00","13:00","14:00","15:00","16:00"] and h["blocks"][-1]["e"] == "17:00", "HOS: 枠 9〜17時")
    # ●の数と一致するか
    n_link = pg.evaluate("document.querySelectorAll('a[href*=\"/top/time/\"]').length")
    check(sum(len(x["free"]) for x in h["blocks"]) == n_link, f"HOS: 空きの数 {n_link}")
    b.close()
print("ALL OK" if ok else "FAILED"); sys.exit(0 if ok else 1)
