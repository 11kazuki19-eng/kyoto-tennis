"""空き通知のテスト：前回との比較、条件、モードの切り替え、ntfy への送信内容、10分おきの確認の流れ"""
import asyncio, datetime as dt, json, os, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scraper"))
import scrape, watch

ok = True
def check(c, m):
    global ok; print(("OK  " if c else "NG  ") + m); ok &= bool(c)

def blk(s, e, free, total=5):
    return {"s": s, "e": e, "free": free, "total": total, "closed": 5 - total}

# 2026-12-21 は月曜、12-26 は土曜
before = {"2026-12-21": [blk("14:00", "16:00", []), blk("16:00", "18:00", []), blk("18:00", "21:00", [2])],
          "2026-12-26": [blk("16:00", "18:00", [])],
          "2026-12-22": [blk("18:00", "21:00", [], total=0)]}
after = {"2026-12-21": [blk("14:00", "16:00", [1]), blk("16:00", "18:00", [3]), blk("18:00", "21:00", [2, 4])],
         "2026-12-26": [blk("16:00", "18:00", [1])],
         "2026-12-22": [blk("18:00", "21:00", [1, 2, 3, 4, 5])],
         "2026-12-23": [blk("18:00", "21:00", [1])]}
state = {"days": {}}
check(watch.diff_and_update(state, "takaragaike", before, "2026-12-19") == [], "初回は通知しない")
ev = watch.diff_and_update(state, "takaragaike", after, "2026-12-19")
got = [(e["date"], e["s"], e["new"]) for e in ev]
check(got == [("2026-12-21", "16:00", [3]), ("2026-12-21", "18:00", [4])], f"平日16–21時の新しい空きだけ通知 {got}")
check(watch.diff_and_update(state, "takaragaike", after, "2026-12-19") == [], "変化がなければ通知しない")
again = {"2026-12-21": [blk("16:00", "18:00", [])]}
watch.diff_and_update(state, "takaragaike", again, "2026-12-19")
again = {"2026-12-21": [blk("16:00", "18:00", [5])]}
check(len(watch.diff_and_update(state, "takaragaike", again, "2026-12-19")) == 1, "埋まってまた空いたら、もう一度通知")
cfg2 = {**watch.CONFIG, "min_free": 2}
st2 = {"days": {}}
watch.diff_and_update(st2, "okazaki", {"2026-12-21": [blk("18:00", "21:00", [])]}, "2026-12-19", cfg2)
check(watch.diff_and_update(st2, "okazaki", {"2026-12-21": [blk("18:00", "21:00", [1])]}, "2026-12-19", cfg2) == [], "min_free=2 なら1面では通知しない")
watch.diff_and_update(state, "takaragaike", {}, "2026-12-22")
check("2026-12-21" not in state["days"]["takaragaike"], "過去の日付は状態から消す")
check(watch.describe({"facility": "okazaki", "date": "2026-12-21", "s": "18:00", "e": "21:00", "free": [1, 2]},
                     {"okazaki": "岡崎"}) == "岡崎 12/21(月) 18–21時 空き2面（第1・第2面）", "通知の文面")
check(watch.describe({"facility": "okazaki", "date": "2026-12-21", "s": "16:00", "e": "17:00", "free": [2]},
                     {"okazaki": "岡崎"}) == "岡崎 12/21(月) 16–17時 空き1面（第2面）", "当日の1時間枠の文面")

# モードの切り替え
t = dt.datetime(2026, 12, 19, 16, 40, tzinfo=scrape.JST)
os.environ.pop("MODE", None)
check(scrape.decide_mode(None, t) == "full", "前回のデータがなければ全部取得")
check(scrape.decide_mode({"updated": "2026-12-19T16:30:00+09:00"}, t) == "watch", "前回の公開から10分なら確認だけ")
check(scrape.decide_mode({"updated": "2026-12-19T16:14:00+09:00"}, t) == "full", "前回の公開から26分なら全部取得")
os.environ["MODE"] = "full"
check(scrape.decide_mode({"updated": "2026-12-19T16:30:00+09:00"}, t) == "full", "MODE=full の指定が優先")
os.environ.pop("MODE")

# ntfy への送信（手元の偽サーバーで受ける）
received = []
class H(BaseHTTPRequestHandler):
    def do_POST(self):
        received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8")))
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a): pass
srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["NTFY_SERVER"] = f"http://127.0.0.1:{srv.server_port}"
os.environ["NTFY_TOPIC"] = "kyoto-tennis-test"
os.environ["GITHUB_REPOSITORY"] = "11kazuki19-eng/kyoto-tennis"
watch.notify(ev, {"takaragaike": "宝が池"}, log=lambda *a: None)
m = received[-1] if received else {}
check(m.get("topic") == "kyoto-tennis-test" and m.get("tags") == ["tennis"], "トピックとタグ")
check(m.get("message", "").splitlines() == ["宝が池 12/21(月) 16–18時 空き1面（第3面）", "宝が池 12/21(月) 18–21時 空き2面（第2・第4面）"], "本文")
check(m.get("click") == "https://11kazuki19-eng.github.io/kyoto-tennis/#d20261221", "押すとその日の表示を開く")
n = len(received); watch.notify([], {}, log=lambda *a: None)
check(len(received) == n, "新しい空きがなければ送らない")

# 10分おきの確認の流れ（取得部分は差し替え）
watch.STATE = Path("/tmp/kyoto-tennis-watch-state.json"); watch.STATE.unlink(missing_ok=True)
calls = []
async def fake_growone(page, facs=None, max_weeks=None):
    calls.append(([f["id"] for f in facs], max_weeks))
    return {"takaragaike": {"courts": [1, 2, 3, 4, 5], "days": {"2026-12-21": [blk("18:00", "21:00", [1, 2])]}},
            "okazaki": {"courts": [1, 2], "days": {"2026-12-21": [blk("18:00", "21:00", [])]}}}
scrape.scrape_growone = fake_growone
prev = {"updated": "2026-12-19T16:30:00+09:00", "facilities": [
    {"id": "takaragaike", "ok": True, "days": {"2026-12-21": [blk("18:00", "21:00", [1])]}},
    {"id": "okazaki", "ok": True, "days": {"2026-12-21": [blk("18:00", "21:00", [])]}}]}
n = len(received)
asyncio.run(scrape.watch_only(prev, t, "2026-12-19"))
check(calls == [(["takaragaike", "okazaki"], 2)], f"宝が池・岡崎の2週間だけ読む {calls}")
check(len(received) == n + 1 and "第1・第2面" in received[-1]["message"], "公開中のデータと比べて新しい空きを通知")
st = json.loads(watch.STATE.read_text(encoding="utf-8"))
check(st["days"]["takaragaike"]["2026-12-21"]["18:00-21:00"]["free"] == [1, 2], "状態を保存")
n = len(received)
asyncio.run(scrape.watch_only(prev, t, "2026-12-19"))
check(len(received) == n, "次の回は保存した状態と比べるので、同じ空きでは通知しない")
watch.STATE.unlink(missing_ok=True)

# 予約システムが一時的に失敗したら、1回だけやり直す
scrape.RETRY_WAIT_SEC = 0
scrape.DEBUG.mkdir(exist_ok=True)
tries = []
async def flaky(page, facs=None, max_weeks=None):
    tries.append(1)
    if len(tries) == 1:
        raise RuntimeError("「ログインせずに空き状況を検索」が見つかりません")
    return await fake_growone(page, facs, max_weeks)
class FakePage:
    async def content(self): return "<html></html>"
scrape.scrape_growone = flaky
g = asyncio.run(scrape.scrape_growone_retry(FakePage(), [], 2))
check(len(tries) == 2 and "takaragaike" in g, "1回目が失敗しても、やり直して取得できる")
async def broken(page, facs=None, max_weeks=None):
    tries.append(1); raise RuntimeError("壊れた")
scrape.scrape_growone = broken
tries.clear()
try:
    asyncio.run(scrape.scrape_growone_retry(FakePage(), [], 2)); raised = False
except RuntimeError:
    raised = True
check(raised and len(tries) == 2, "2回続けて失敗したら、やり直しは1回だけで失敗にする")
srv.shutdown()
print("ALL OK" if ok else "FAILED"); sys.exit(0 if ok else 1)
