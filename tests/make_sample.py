"""表示ページの確認用サンプルデータ（架空の空き状況）"""
import json, random, datetime as dt
random.seed(11)
start = dt.date(2026, 12, 18)
def growone_days(n_courts, busy):
    days = {}
    for i in range(45):
        d = start + dt.timedelta(days=i)
        if d > dt.date(2027, 1, 31): break
        closed = dt.date(2026, 12, 29) <= d <= dt.date(2027, 1, 3)
        spans = [(h, h + 1) for h in range(8, 21)] if i == 0 else [(8,10),(10,12),(12,14),(14,16),(16,18),(18,21)]
        blocks = []
        for s, e in spans:
            if closed:
                blocks.append({"s": f"{s:02d}:00", "e": f"{e:02d}:00", "free": [], "total": 0, "closed": n_courts}); continue
            p = busy * (1.5 if s >= 16 or d.weekday() >= 5 else 0.8)
            free = [c for c in range(1, n_courts + 1) if random.random() > min(p, 0.97)]
            blocks.append({"s": f"{s:02d}:00", "e": f"{e:02d}:00", "free": free, "total": n_courts, "closed": 0})
        days[d.isoformat()] = blocks
    return days
def hos_days():
    days = {}
    for i in range(1, 45):
        d = start + dt.timedelta(days=i)
        if d > dt.date(2027, 1, 31): break
        blocks = []
        for h in range(9, 17):
            p = 0.75 if d.weekday() >= 5 else 0.35
            blocks.append({"s": f"{h:02d}:00", "e": f"{h+1:02d}:00", "free": [c for c in range(1, 15) if random.random() > p], "total": 14, "closed": 0})
        days[d.isoformat()] = blocks
    return days
G = "https://g-kyoto.growone.net/eshisetsu/menu/Welcome.cgi"
data = {"updated": "2026-12-18T21:05:12+09:00", "sample": True, "errors": [], "facilities": [
  {"id": "takaragaike", "name": "宝が池", "note": "京都府・市町村共同施設予約システム", "url": G, "courts": [1,2,3,4,5], "days": growone_days(5, 0.6), "updated": "2026-12-18T21:05:12+09:00", "ok": True},
  {"id": "okazaki", "name": "岡崎", "note": "京都府・市町村共同施設予約システム", "url": G, "courts": [1,2], "days": growone_days(2, 0.55), "updated": "2026-12-18T21:05:12+09:00", "ok": True},
  {"id": "saiin", "name": "西院", "note": "京都府・市町村共同施設予約システム", "url": G, "courts": list(range(1,17)), "days": growone_days(16, 0.5), "updated": "2026-12-18T21:05:12+09:00", "ok": True},
  {"id": "mukaijima", "name": "向島", "note": "HOS向島テニスコート・Web予約は前日まで", "url": "https://hos-mukaijima-tennis.com/reservation/", "courts": list(range(1,15)), "days": hos_days(), "updated": "2026-12-18T20:05:40+09:00", "ok": False, "error": "取得に失敗しました"},
]}
json.dump(data, open("tests/sample-data.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print("sample written", sum(len(f["days"]) for f in data["facilities"]))
