"""空き通知：前回見たときに予約済みだった枠が空いたら、ntfy でスマホに知らせる。

状態（前回の空き）は state/watch.json に置く。GitHub Actions では cache で次の回に引き継ぐ。
条件は scraper/watch.json で決める。通知先のトピック名は環境変数 NTFY_TOPIC（GitHub の Secrets）。
"""
import datetime as dt
import json
import os
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "state" / "watch.json"
CONFIG = json.loads((HERE / "watch.json").read_text(encoding="utf-8"))
WEEKDAY_JA = "月火水木金土日"


def load_state(prev_data=None, facilities=None):
    """前回の状態。なければ公開中の data.json から作る（初回でも、その時点からの変化を拾えるように）"""
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        pass
    state = {"days": {}}
    for f in (prev_data or {}).get("facilities", []):
        if f["id"] in (facilities or CONFIG["facilities"]) and f.get("ok"):
            state["days"][f["id"]] = {d: {key(b): b for b in blocks} for d, blocks in f.get("days", {}).items()}
    return state


def save_state(state, now):
    state["updated"] = now.isoformat()
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def key(b):
    return f"{b['s']}-{b['e']}"


def matches(date, b, cfg=CONFIG):
    wd = dt.date.fromisoformat(date).weekday()
    return wd in cfg["weekdays"] and b["s"] >= cfg["from"] and b["e"] <= cfg["to"]


def diff_and_update(state, fac_id, days, today, cfg=CONFIG):
    """今回読んだ日付について前回と比べ、条件に合う「新しく空いた枠」を返す。状態は今回の内容に置き換える"""
    events = []
    old_days = state["days"].setdefault(fac_id, {})
    for date, blocks in days.items():
        old = old_days.get(date)
        for b in blocks:
            if old is None or not matches(date, b, cfg):
                continue
            ob = old.get(key(b))
            if ob is None or ob["total"] == 0:      # 初めて見る枠・受付開始前だった枠は通知しない
                continue
            new = sorted(set(b["free"]) - set(ob["free"]))
            if new and len(b["free"]) >= cfg["min_free"]:
                events.append({"facility": fac_id, "date": date, "s": b["s"], "e": b["e"],
                               "free": b["free"], "new": new})
        old_days[date] = {key(b): b for b in blocks}
    for d in [d for d in old_days if d < today]:
        del old_days[d]
    return events


def describe(ev, names):
    d = dt.date.fromisoformat(ev["date"])
    h = lambda t: str(int(t[:2])) if t.endswith(":00") else t
    courts = "・".join(f"第{c}" for c in ev["free"])
    return (f"{names.get(ev['facility'], ev['facility'])} {d.month}/{d.day}({WEEKDAY_JA[d.weekday()]}) "
            f"{h(ev['s'])}–{h(ev['e'])}時 空き{len(ev['free'])}面（{courts}面）")


def site_url(date=None):
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" not in repo:
        return None
    owner, name = repo.split("/", 1)
    url = f"https://{owner.lower()}.github.io/{name}/"
    return url + ("#d" + date.replace("-", "") if date else "")


def send(title, message, click=None, log=print):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        log("  通知先（NTFY_TOPIC）が未設定のため送りません")
        return False
    body = {"topic": topic, "title": title, "message": message, "tags": ["tennis"], "priority": 4}
    if click:
        body["click"] = click
    req = urllib.request.Request(os.environ.get("NTFY_SERVER", "https://ntfy.sh"),
                                 data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            log(f"  通知を送りました（HTTP {r.status}）")
            return True
    except Exception as e:
        log(f"  通知の送信に失敗: {e!r}")
        return False


def notify(events, names, log=print):
    if not events:
        log("  新しい空き: なし")
        return
    events = sorted(events, key=lambda e: (e["date"], e["s"], e["facility"]))
    lines = [describe(e, names) for e in events]
    for l in lines:
        log("  新しい空き:", l)
    dates = {e["date"] for e in events}
    send("テニスコートに空きが出ました", "\n".join(lines[:15]) + ("\nほか" if len(lines) > 15 else ""),
         site_url(next(iter(dates)) if len(dates) == 1 else None), log)
