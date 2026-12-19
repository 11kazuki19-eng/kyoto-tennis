# テニスコート空き状況（京都）

宝が池・岡崎・西院・向島のテニスコートの空き状況を30分ごとに自動で集めて、1つのページで見られるようにするサイトです。
GitHub Actions が取得し、GitHub Pages で公開します。サーバーやお金はいりません。

- 一覧：日付ごとに「8–12時／12–16時／16–18時／18–21時」の最大空き面数（施設の合計）
- 日別：時間ごとに、施設ごとの空き面数と空いている面の番号（2〜3時間まとめての枠はそのまま表示）
- 上の施設ボタンで、表示する施設を絞り込めます（ブラウザに記憶されます）

## 取得元

| 施設 | 取得元 | 取れる範囲 |
|---|---|---|
| 宝が池・岡崎・西院 | 京都府・市町村共同施設予約システム（ログインなしの空き状況照会） | 今日から、予約を受け付けている日まで |
| 向島 | HOS 向島テニスコートのコート予約フォーム | 明日から、Web予約を受け付けている日まで（当日は電話のみ） |

京都御苑は窓口での申込みのみなので対象外です。

## 公開までの手順（初回だけ）

1. GitHub で新しいリポジトリを作る（例：`kyoto-tennis`）。**Public** にしてください（無料プランの GitHub Pages は公開リポジトリが必要です）。
2. このフォルダの中身をそのリポジトリに push する。
   ```bash
   cd kyoto-tennis
   git init -b main
   git add .
   git commit -m "first commit"
   git remote add origin https://github.com/<ユーザー名>/kyoto-tennis.git
   git push -u origin main
   ```
3. リポジトリの **Settings → Pages** で、**Source** を **GitHub Actions** にする。
4. **Actions** タブで `update` ワークフローを開き、**Run workflow** を押す（push でも自動で1回動きます）。
5. 数分で `https://<ユーザー名>.github.io/kyoto-tennis/` に表示されます。以後は日本時間 7〜23時台の毎時5分・35分ごろに自動で更新されます。

## 空き通知（宝が池・岡崎）

平日の16〜21時の枠で、前回見たときに予約済みだった面が空いたら（キャンセルが出たら）、スマホに通知します。条件は `scraper/watch.json` で変えられます。

- 通知は [ntfy](https://ntfy.sh/) アプリで受け取ります。アカウントはいりません。アプリでトピック名を登録した人全員に届きます。
- トピック名は実質パスワードなので、推測されにくい名前にして、リポジトリの **Settings → Secrets and variables → Actions** に `NTFY_TOPIC` として登録します（コードには書かない）。
- Actions の **Run workflow** で `test` を選ぶと、テスト通知を送れます。

### 10分おきに動かす（外部の cron サービス）

GitHub の定期実行（schedule）は遅れたり飛ばされたりしやすいので、[cron-job.org](https://cron-job.org/) から10分おきに呼び出します。

1. GitHub の **Settings → Developer settings → Personal access tokens → Fine-grained tokens** で鍵を作る。Repository access は `kyoto-tennis` だけ、Permissions は **Actions: Read and write** だけ。
2. cron-job.org で次のジョブを作る。
   - URL：`https://api.github.com/repos/<ユーザー名>/kyoto-tennis/actions/workflows/update.yml/dispatches`
   - 実行時刻：10分おき（タイムゾーン Asia/Tokyo）。日本時間 0〜6時台の呼び出しはワークフロー側で何もせずに終わります
   - Request method：`POST`
   - Headers：`Authorization: Bearer <作った鍵>`、`Accept: application/vnd.github+json`
   - Request body：`{"ref":"main","inputs":{"mode":"auto"}}`

`mode=auto` では、前回の公開から25分以上たっていれば全部を取得して公開し、そうでなければ宝が池・岡崎の直近2週間だけを見て通知の確認をします（予約システムへのアクセスは1回4ページほど）。

## うまくいかないとき

- **Actions が赤（失敗）になる**：実行結果の `Scrape` のログに、どこで止まったかが出ます。失敗時の画面は `debug` という Artifact に保存されます。
- **一部の施設だけ古い**：その施設の取得に失敗した回は、前回のデータを残して「最新の取得に失敗」と表示します。
- **予約サイトの作りが変わった**：`scraper/growone_extract.js`（予約システム）か `scraper/hos_extract.js`（向島）を直します。ローカルでのテストは下記。
- **60日間リポジトリに変更がないと**、GitHub が定期実行を止めることがあります。そのときは Actions タブで再度有効にしてください。

## 設定を変える

`scraper/scrape.py` の先頭にあります。

- 施設を増やす：`GROWONE_FACILITIES` に追加します。`key` は予約システムの施設選択画面のチェックボックスの値です（分からなければ `page` に「○○公園」を書けば名前で探します）。
- 取得の間隔：cron-job.org の実行間隔と、`scraper/scrape.py` の `FULL_EVERY_MIN`（公開の間隔、既定 25分）。相手のサイトに負担をかけないよう、確認は10分、公開は30分より短くしないでください。
- 向島を読む日数：ふだんは直近 `HOS_NEAR_DAYS`（既定 14日）だけ読み、約 `HOS_FULL_EVERY_H`（既定 3時間）ごとに全期間（最大 `HOS_MAX_DAYS` = 45日）を読みます。Actions で手動実行したときは全期間を読みます。
- ページ読み込みの間隔：`PAUSE_SEC`（既定 1秒）。

## ローカルで動かす

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r scraper/requirements.txt
python -m playwright install chromium
python scraper/scrape.py          # docs/data.json ができる
python -m http.server -d docs 8000   # http://localhost:8000 で表示を確認
```

テスト（実際のページと同じ構造の再現ページで抽出処理を確認）：

```bash
python tests/test_extract.py
python tests/test_pipeline.py
```

表示だけ確かめたい時は `tests/sample-data.json`（架空のデータ）を `docs/data.json` にコピーしてください。

## 注意

- 取得は30分に1回（向島の2週間より先は約3時間に1回）、空き通知の確認は10分に1回、ページ読み込みの間に1秒ずつ待つようにしています。間隔を短くしないでください。
- 空き状況は取得した時点のものです。予約は各施設のサイトで行ってください。
- 予約システムや予約フォームの利用規約を確認のうえ、サークル内での利用にとどめてください。
