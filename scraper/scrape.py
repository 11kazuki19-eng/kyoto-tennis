#!/usr/bin/env python3
"""京都のテニスコートの空き状況を集めて docs/data.json に書く。

取得元
  - 京都府・市町村共同施設予約システム（宝が池・岡崎・西院）
      ログインせずに空き状況を検索 → 利用目的「テニス」→ 施設を選ぶ → 7日表示を「次の7日分」で送る
      （31日表示は面数が多いとサーバーがエラーを返すので使わない）
  - HOS 向島テニスコート
      予約ページのカレンダーでリンクがある日（＝Web予約を受け付けている日）だけ日別ページを読む
      （受付期間外の日は全部「●」と表示されるため）
      1日1ページで数が多いので、ふだんは直近2週間だけ読み、全期間は約3時間ごとに読む

どちらかの取得に失敗しても、前回の data.json にあるその施設のデータを残す（stale として印を付ける）。
"""
import asyncio
import datetime as dt
import json
import os
import re
import sys
import time
import traceback
import urllib.request
from pathlib import Path

from playwright.async_api import async_playwright

import watch

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data.json"
DEBUG = ROOT / "debug"
JST = dt.timezone(dt.timedelta(hours=9))
HERE = Path(__file__).resolve().parent

# ---------------- 設定 ----------------
GROWONE_WELCOME = "https://g-kyoto.growone.net/eshisetsu/menu/Welcome.cgi"
# checkMeisaiUniqKey は施設選択画面のチェックボックスの値。見つからない時は title（「京都市○○テニスコートを選択」）で探す
GROWONE_FACILITIES = [
    {"id": "takaragaike", "name": "宝が池", "page": "宝が池公園", "key": "261009_001_05_02_02"},
    {"id": "okazaki", "name": "岡崎", "page": "岡崎公園", "key": "261009_001_07_02_02"},
    {"id": "saiin", "name": "西院", "page": "西院公園", "key": "261009_001_17_01_02"},
]
GROWONE_MAX_WEEKS = int(os.environ.get("GROWONE_MAX_WEEKS", 8))

HOS = {"id": "mukaijima", "name": "向島", "note": "HOS向島テニスコート・Web予約は前日まで",
       "url": "https://hos-mukaijima-tennis.com/reservation/"}
HOS_MAX_DAYS = int(os.environ.get("HOS_MAX_DAYS", 45))
# 向島はページ数が多いので、ふだんは直近だけ読み、全期間は約3時間ごとに読む
HOS_NEAR_DAYS = int(os.environ.get("HOS_NEAR_DAYS", 14))
HOS_FULL_EVERY_H = float(os.environ.get("HOS_FULL_EVERY_H", 3))

PAUSE = float(os.environ.get("PAUSE_SEC", 1.0))   # 相手のサーバーに負担をかけないよう、ページ読み込みの間に待つ秒数
TIMEOUT = 60_000
# MODE=auto のとき、前回の公開からこの分数以上たっていたら全部を取り直して公開する（それ以外は空き通知の確認だけ）
FULL_EVERY_MIN = float(os.environ.get("FULL_EVERY_MIN", 25))
# 予約システムが一時的に重いときなどに備え、失敗したらこの秒数待って1回だけやり直す
RETRY_WAIT_SEC = float(os.environ.get("RETRY_WAIT_SEC", 30))

GROWONE_EXTRACT = (HERE / "growone_extract.js").read_text(encoding="utf-8")
HOS_EXTRACT = (HERE / "hos_extract.js").read_text(encoding="utf-8")


def js_expr(src: str) -> str:
    """先頭のコメント行を除いて、page.evaluate に渡せる関数式にする"""
    return "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("//")).strip()


def now_jst() -> dt.datetime:
    return dt.datetime.now(JST).replace(microsecond=0)


def log(*a):
    print(f"[{now_jst():%H:%M:%S}]", *a, flush=True)


# ---------------- 京都府・市町村共同施設予約システム ----------------
STEP_SEARCH_JS = r"""async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const radio = (name, text) => {
    const all = [...document.querySelectorAll('input[type=radio]')];
    const lab = r => r.labels && r.labels[0] ? r.labels[0].textContent.trim() : '';
    return all.find(r => r.name === name && lab(r) === text) || all.find(r => lab(r) === text);
  };
  const link = [...document.querySelectorAll('a')].find(a => a.textContent.includes('ログインせずに空き状況を検索'));
  if (!link) throw new Error('「ログインせずに空き状況を検索」が見つかりません');
  link.click(); await wait(600);
  for (const [name, text] of [['yoyakuMode', '施設の空き照会／予約申込'], ['jouken1', '利用目的で検索'], ['catSel1', 'スポーツ'], ['genSel1', 'テニス']]) {
    const r = radio(name, text);
    if (!r) throw new Error('選択肢が見つかりません: ' + text);
    (r.labels && r.labels[0] ? r.labels[0] : r).click();
    await wait(500);
    if (!r.checked) throw new Error('選べませんでした: ' + text);
  }
  return true;
}"""

CLICK_BUTTON_JS = r"""(text) => {
  const b = [...document.querySelectorAll('button,a,input[type=button],input[type=submit]')].find(x => (x.textContent || x.value || '').includes(text));
  if (!b) throw new Error('ボタンが見つかりません: ' + text);
  b.click();
  return true;
}"""

SELECT_FACILITIES_JS = r"""(list) => {
  const got = [];
  for (const f of list) {
    let i = document.querySelector(`input[name=checkMeisaiUniqKey][value="${f.key}"]`);
    if (!i) {
      const tr = [...document.querySelectorAll('tr[title]')].find(t => t.title.includes(f.page + 'テニスコート'));
      i = tr && tr.querySelector('input[type=checkbox]');
    }
    if (!i) continue;
    if (!i.checked) (i.closest('tr') || i).click();
    if (!i.checked) i.checked = true;
    got.push(f.page);
  }
  return got;
}"""

HAS_NEXT_JS = r"""() => !![...document.querySelectorAll('a')].find(a => a.textContent.includes('次の7日分'))"""


async def click_and_wait(page, text):
    async with page.expect_navigation(timeout=TIMEOUT, wait_until="domcontentloaded"):
        await page.evaluate(CLICK_BUTTON_JS, text)
    await page.wait_for_load_state("load", timeout=TIMEOUT)


async def scrape_growone(page, facs=None, max_weeks=None):
    """戻り値: {施設id: {"courts": [...], "days": {date: [blocks]}}}。facs・max_weeks で施設と週数を絞れる"""
    facs = facs or GROWONE_FACILITIES
    max_weeks = max_weeks or GROWONE_MAX_WEEKS
    log("予約システム: トップページ")
    await page.goto(GROWONE_WELCOME, timeout=TIMEOUT, wait_until="load")
    await page.evaluate(STEP_SEARCH_JS)
    await click_and_wait(page, "選択した条件で次へ")
    await asyncio.sleep(PAUSE)

    log("予約システム: 施設を選択")
    got = await page.evaluate(SELECT_FACILITIES_JS, facs)
    if not got:
        raise RuntimeError("施設選択画面で対象の施設が見つかりませんでした")
    log("  選択:", "、".join(got))
    await click_and_wait(page, "選択した施設で検索")

    result = {f["id"]: {"courts": [], "days": {}} for f in facs if f["page"] in got}
    for week in range(max_weeks):
        await asyncio.sleep(PAUSE)
        res = await page.evaluate(js_expr(GROWONE_EXTRACT))
        st = res["stats"]
        log(f"  週{week + 1}: 表 {st['read']}/{st['tables']}  状態 {st['kinds']}")
        if st.get("unknown"):
            log("  判別できないマス:", st["unknown"])
        if not res["facilities"]:
            raise RuntimeError("空き状況の表が読めませんでした")
        seen = {d for r in result.values() for d in r["days"]}
        if seen and {d for f in res["facilities"].values() for d in f["days"]} <= seen:
            break                                   # 「次の7日分」を押しても先に進まなかった（受付期間の終わり）
        if not merge_week(result, res):            # 1週間まるごと「施設を利用できません」なら、受付期間の先まで来たので終わる
            break
        if not await page.evaluate(HAS_NEXT_JS):
            break
        await click_and_wait(page, "次の7日分")

    trim_tail(result)
    return result


def merge_week(result, res):
    """1週間分の抽出結果を施設idごとにまとめる。予約できる枠が1つでもあれば True"""
    by_page = {f["page"]: f for f in GROWONE_FACILITIES}
    bookable = False
    for name, f in res["facilities"].items():
        conf = by_page.get(name) or next((c for p, c in by_page.items() if p in name or name in p), None)
        if not conf:
            log("  （対象外の施設）", name)
            continue
        r = result.setdefault(conf["id"], {"courts": [], "days": {}})
        r["courts"] = sorted(set(r["courts"]) | set(f["courts"]))
        for date, blocks in f["days"].items():
            r["days"][date] = blocks
            if any(b["total"] > 0 for b in blocks):
                bookable = True
    return bookable


def trim_tail(result):
    """末尾の「全部利用できない日」（まだ予約受付前の日）は落とす。年末年始などの途中の休みは残す"""
    for r in result.values():
        dates = sorted(r["days"])
        while dates and not any(b["total"] > 0 for b in r["days"][dates[-1]]):
            r["days"].pop(dates.pop())


async def scrape_growone_retry(page, facs=None, max_weeks=None):
    """予約システムの取得。失敗したら少し待って1回だけやり直す"""
    try:
        return await scrape_growone(page, facs, max_weeks)
    except Exception as e:
        log(f"予約システムの取得に失敗（{e}）。{RETRY_WAIT_SEC:.0f}秒待ってやり直します")
        try:
            (DEBUG / "growone-1st.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        await asyncio.sleep(RETRY_WAIT_SEC)
        return await scrape_growone(page, facs, max_weeks)


# ---------------- HOS 向島 ----------------
def probe(url):
    """ブラウザを使わずに1回だけ取りに行き、つながるかどうかと時間をログに出す（原因調べ用）"""
    t = time.monotonic()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            n = len(r.read())
            log(f"  接続確認: HTTP {r.status}  {n:,} bytes  {time.monotonic() - t:.1f}秒")
    except Exception as e:
        log(f"  接続確認: 失敗 {e!r}  {time.monotonic() - t:.1f}秒")


async def goto_html(page, url, selector, tries=2):
    """HTML が届いた時点で次へ進む（画像や外部のスクリプトの読み込み完了は待たない）。失敗したら1回だけやり直す"""
    for i in range(tries):
        try:
            await page.goto(url, timeout=TIMEOUT, wait_until="domcontentloaded")
            await page.wait_for_selector(selector, timeout=20_000)
            return
        except Exception as e:
            if i == tries - 1:
                raise
            log(f"  読み込みをやり直します（{type(e).__name__}）: {url}")
            await asyncio.sleep(5)


def hos_needs_full(old, started):
    """向島の全期間を読み直す回かどうか。前回の全期間取得から約3時間たっていたら True"""
    if os.environ.get("HOS_FULL") == "1":
        return True
    if not old or not old.get("ok") or not old.get("fullUpdated"):
        return True
    try:
        age = started - dt.datetime.fromisoformat(old["fullUpdated"])
    except ValueError:
        return True
    # 30分おきの実行が数分ずれても3時間ごとに収まるよう、15分の余裕を見る
    return age >= dt.timedelta(hours=HOS_FULL_EVERY_H) - dt.timedelta(minutes=15)


async def scrape_hos(page, old=None, full=True, started=None):
    """full=False のときは直近 HOS_NEAR_DAYS 日だけ読み、その先は前回の全期間取得のデータを使う"""
    started = started or now_jst()
    log("向島: 予約カレンダー（" + ("全期間" if full else f"直近{HOS_NEAR_DAYS}日") + "）")
    await asyncio.to_thread(probe, HOS["url"])
    await goto_html(page, HOS["url"], 'a[href*="/reservation/top/court/"]')
    hrefs = await page.evaluate(
        r"""() => [...new Set([...document.querySelectorAll('a[href*="/reservation/top/court/"]')].map(a => a.href))]"""
    )
    dates = sorted({"-".join(m.groups()) for h in hrefs if (m := re.search(r"court/(\d{4})/(\d\d)/(\d\d)", h))})
    if not dates:
        raise RuntimeError("予約できる日付が見つかりませんでした")
    log(f"  受付中: {dates[0]} 〜 {dates[-1]}（{len(dates)}日）")
    out = {"courts": [], "days": {}}
    for d in dates[:HOS_MAX_DAYS if full else HOS_NEAR_DAYS]:
        await asyncio.sleep(PAUSE)
        y, m, dd = d.split("-")
        try:
            await goto_html(page, f"https://hos-mukaijima-tennis.com/reservation/top/court/{y}/{m}/{dd}", "table")
        except Exception as e:
            log(f"  読めませんでした（{type(e).__name__}）:", d)
            continue
        res = await page.evaluate(js_expr(HOS_EXTRACT))
        if not res or not res["blocks"]:
            log("  表が読めません:", d)
            continue
        out["courts"] = sorted(set(out["courts"]) | set(res["courts"]))
        out["days"][d] = res["blocks"]
    if not out["days"]:
        raise RuntimeError("日別ページが1日も読めませんでした")
    if full:
        out["fullUpdated"] = started.isoformat()
    else:
        # 今回読まなかった日（2週間より先など）は、受付中の日に限って前回のデータを使う
        open_days = set(dates)
        kept = {d: b for d, b in old["days"].items() if d in open_days and d not in out["days"]}
        out["days"].update(kept)
        out["courts"] = sorted(set(out["courts"]) | set(old.get("courts", [])))
        out["fullUpdated"] = old["fullUpdated"]
        log(f"  前回の全期間取得（{old['fullUpdated']}）から {len(kept)}日分を使用")
    out["days"] = dict(sorted(out["days"].items()))
    return out


# ---------------- まとめ ----------------
def set_output(**kw):
    """GitHub Actions の次の手順に値を渡す（公開するかどうか）"""
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            for k, v in kw.items():
                f.write(f"{k}={v}\n")


def decide_mode(prev, started):
    mode = (os.environ.get("MODE") or "auto").strip().lower()
    if mode in ("full", "watch", "test"):
        return mode
    try:
        age = started - dt.datetime.fromisoformat(prev["updated"])
    except Exception:
        return "full"
    return "full" if age >= dt.timedelta(minutes=FULL_EVERY_MIN) else "watch"


def check_watch(state, g, today):
    """取得結果のうち通知対象の施設について、新しく空いた枠を探して知らせる"""
    names = {f["id"]: f["name"] for f in GROWONE_FACILITIES}
    events = []
    for fid in watch.CONFIG["facilities"]:
        if fid in g:
            events += watch.diff_and_update(state, fid, g[fid]["days"], today)
    watch.notify(events, names, log)


async def watch_only(prev, started, today):
    """10分おきの確認：通知対象の施設の直近だけ読み、新しい空きを知らせる。公開はしない"""
    facs = [f for f in GROWONE_FACILITIES if f["id"] in watch.CONFIG["facilities"]]
    state = watch.load_state(prev)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        ctx = await browser.new_context(locale="ja-JP", timezone_id="Asia/Tokyo", viewport={"width": 1280, "height": 900})
        page = await ctx.new_page()
        page.on("dialog", lambda d: (log("  ダイアログ:", d.message), asyncio.ensure_future(d.dismiss())))
        try:
            g = await scrape_growone_retry(page, facs, watch.CONFIG["weeks"])
        finally:
            await browser.close()
    check_watch(state, g, today)
    watch.save_state(state, started)


def load_previous():
    try:
        return json.loads(OUT.read_text(encoding="utf-8"))
    except Exception:
        return None


async def main():
    started = now_jst()
    today = started.date().isoformat()
    prev = load_previous()
    prev_fac = {f["id"]: f for f in (prev or {}).get("facilities", [])}
    DEBUG.mkdir(exist_ok=True)
    mode = decide_mode(prev, started)
    log("モード:", {"full": "全部を取得して公開", "watch": "空き通知の確認だけ", "test": "テスト通知"}[mode])
    set_output(deploy="true" if mode == "full" else "false")

    if mode == "test":
        ok = watch.send("テスト通知", "空き通知の設定ができました。条件に合う空きが出たら、ここに届きます。", watch.site_url(), log)
        sys.exit(0 if ok else 1)
    if mode == "watch":
        try:
            await watch_only(prev, started, today)
        except Exception as ex:
            log(f"空き通知の確認に失敗: {ex}")
            traceback.print_exc()
            sys.exit(1)
        return

    facilities, errors, ok_count = [], [], 0

    def entry(base, data, ok, err=None):
        e = {"id": base["id"], "name": base["name"], "note": base.get("note", ""), "url": base["url"]}
        if ok:
            e.update(courts=data["courts"], days=data["days"], updated=started.isoformat(), ok=True)
            if data.get("fullUpdated"):
                e["fullUpdated"] = data["fullUpdated"]
        else:
            old = prev_fac.get(base["id"])
            if old:   # 前回のデータを残す（過去の日付は捨てる）
                e.update(courts=old.get("courts", []), days={d: b for d, b in old.get("days", {}).items() if d >= today},
                         updated=old.get("updated"), ok=False)
                if old.get("fullUpdated"):
                    e["fullUpdated"] = old["fullUpdated"]
            else:
                e.update(courts=[], days={}, updated=None, ok=False)
            e["error"] = err
        return e

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        ctx = await browser.new_context(locale="ja-JP", timezone_id="Asia/Tokyo", viewport={"width": 1280, "height": 900})
        page = await ctx.new_page()
        page.on("dialog", lambda d: (log("  ダイアログ:", d.message), asyncio.ensure_future(d.dismiss())))

        # 京都府・市町村共同施設予約システム
        try:
            g = await scrape_growone_retry(page)
            ok_count += 1
            try:   # 空き通知（失敗してもサイトの更新は続ける）
                state = watch.load_state(prev)
                check_watch(state, g, today)
                watch.save_state(state, started)
            except Exception:
                log("空き通知の確認に失敗")
                traceback.print_exc()
        except Exception as ex:
            g = None
            msg = f"予約システムの取得に失敗: {ex}"
            log(msg)
            traceback.print_exc()
            errors.append(msg)
            try:
                await page.screenshot(path=str(DEBUG / "growone.png"), full_page=True)
                (DEBUG / "growone.html").write_text(await page.content(), encoding="utf-8")
            except Exception:
                pass
        for f in GROWONE_FACILITIES:
            base = {**f, "note": "京都府・市町村共同施設予約システム", "url": GROWONE_WELCOME}
            if g is not None and f["id"] in g:
                facilities.append(entry(base, g[f["id"]], True))
            else:
                facilities.append(entry(base, None, False, "取得に失敗しました" if g is None else "施設が見つかりませんでした"))

        # HOS 向島
        try:
            old = prev_fac.get(HOS["id"])
            full = hos_needs_full(old, started)
            if not full:   # 前回の日付のうち過去の日は捨ててから渡す
                old = {**old, "days": {d: b for d, b in old.get("days", {}).items() if d >= today}}
            h = await scrape_hos(page, old, full, started)
            facilities.append(entry(HOS, h, True))
            ok_count += 1
        except Exception as ex:
            msg = f"向島の取得に失敗: {ex}"
            log(msg)
            traceback.print_exc()
            errors.append(msg)
            facilities.append(entry(HOS, None, False, "取得に失敗しました"))
            try:
                (DEBUG / "hos.html").write_text(await page.content(), encoding="utf-8")
                await page.screenshot(path=str(DEBUG / "hos.png"), full_page=True, timeout=15_000)
            except Exception:
                pass
        await browser.close()

    data = {"updated": now_jst().isoformat(), "facilities": facilities, "errors": errors}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log("書き出し:", OUT, f"{OUT.stat().st_size:,} bytes")
    for f in facilities:
        days = sorted(f["days"])
        log(f"  {f['name']}: {'OK' if f['ok'] else '前回のまま'}  {days[0] if days else '-'} 〜 {days[-1] if days else '-'}  {len(f['courts'])}面")
    if ok_count == 0:
        sys.exit(1)   # 全部失敗したら Actions を失敗にして気づけるようにする


if __name__ == "__main__":
    asyncio.run(main())
