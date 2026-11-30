# V原文から発話を逆算するハーネス

Vの発話を読んで、記憶にある事実と、実際の口の運びを別々に記録する。発話の運びには、口を開く、事実を話す、思い出す、見積もる、言い直す、反応を投げる、聞き手に話す、考えを述べる、の8種類がある。コンパイラは原文全体と注釈の連結を検査し、発話側へ運びと根拠IDだけを渡す。

同じ一息にある運びは1回の生成にまとめる。直前の実発話に依存する言い直しは、該当箇所に `split_before` を付けて区切れる。続きには確定した本文を一字ずつ戻す。静かな箇所にフィラーを一律で挿入する設定は設けていない。記憶の状態・確かさとテキストの受け渡しは検査できる。ライブ感や出力の意味は全文の比較で確認する。

## 発話プロファイル

- 既定の `reference` は原文から抽出した運びを渡す。`plain` は同じ記憶を運びの指定なしで渡す。
- `experience-v1` は記憶ごとの視点 `standpoint`（`speaker`、`reported`、`unspecified`）、時点 `time`、先に口に出す具体 `foreground` を渡す。話者自身の体験と人から聞いた話を区別できるようにする。
- `live-restart-v1` は同じ記憶と視点に、必要な運びだけ任意の `oral` を付けられる。`reentry` は直前から話をつなぐ短い声、`search` は思い出すまでの一拍、`restart` は出かけた言葉をその場で言い直す運び。指定された運びが含まれるターンだけに指示が届く。出した言葉は本文と履歴にそのまま保持する。事実を持たない `open` を先に確定する構成では、次の運びに `after` と `split_before` を付けて `pickup` で受けられる。口の動きの指示が付いた回に事実がなければ、その一拍で止めるようモデルに伝える。

- `live-restart-v1` の `phrase-start` と `phrase-revise` は、内容のある言いかけと、その直後の言い直しを隣接する二回に分ける。先の返答には、本文の実際の末尾を `wording` として添える。続きには同じ一息の末尾をそのまま渡し、本文に含めた言い直しの語句を `wording` で記録する。結果の本文と比較HTMLは二回の実発話をつないで表示する。語句の一致は発話記録の検査で使う。言い直しの自然さ、途中で残した事実、確かさは別途本文で確認する。

- `turn-pivots-v1` は同じ生成回の二つの運びを、根拠IDと一緒に関係付ける。後ろの運びに `after` と `pivot` を指定する。`replace_estimate` は概算の訂正、`narrow_claim` は最初の言い方が当てはまる範囲の限定、`embody` は感想から体の動きへの移行、`counter_expectation` は見込みや希望を変える事情への切り返し。どちらの運びにも記憶の根拠が要る。表示された前後関係、視点、記憶の確かさを使って一回で発話する。記憶の説明文と口にする内容を分けたいときは、該当する事実に `spoken_text` を指定できる。元の `text` は計画に保持し、このプロファイルの発話リクエストには `spoken_text` を使う。事実ID、状態、時点、根拠語は共通。

- `recall-v1` は言葉を探す回と結果が出る回を分ける。根拠IDを持つ `recall` の運びに `recall: search` を付け、その直後の別の回に `after`、`split_before` と `resolved`（確定）、`tentative`（候補）、`unresolved`（未解決）のいずれかを指定する。結果の事実は検索前の運びに割り当てられない。次のリクエストで実際の探りを履歴として渡す。結果の根拠の確かさは状態と一致させる。候補の言い方を短いメモにしたい場合は、元の記憶と確かさを保ったまま `spoken_text` を使える。検索も発話用メモも指定していない回の要求は通常の発話と一致する。

- `composed-v1` は、言葉探しと切り返しを同じセッションで使う。指定した回だけ `recall` や `pivot` を渡し、結果を思い出す回にも別の根拠付き切り返しを置ける。コメント・観測はこれまでと同じ入口で、直前の実発話のあとに追加する。何も指定していない回は通常の発話要求と一致する。

## ファイルとCLI

リポジトリ直下で起動する。パスはすべて明示する。記憶と原文は利用者のローカルデータで、ここに同梱していない。

```powershell
python -X utf8 -B -m v5.spoken_harness compile-reference memory.json reference.json plan.json
python -X utf8 -B -m v5.spoken_harness init plan.json session.sqlite
python -X utf8 -B -m v5.spoken_harness request session.sqlite --output request_1.json
python -X utf8 -B -m v5.spoken_harness submit session.sqlite reply_1.json
python -X utf8 -B -m v5.spoken_harness result session.sqlite --output result.json
python -X utf8 -B -m v5.spoken_harness audit-history session.sqlite --output history_check.json
```

`request` が `null` になるまで、リクエストと返答を往復する。返答は `request_id`、`text`、実際に口にした `used_facts` を持つJSON。拒否した返答もセッションに記録され、元のリクエストを保つ。ターンIDの取り違えと、同一リクエストの再確定を防ぐ。各ターンでモデルに提示する材料を絞る。発話の意味をID申告や語句の一致だけで承認しない。

`audit-history` は直前に聞こえた一まとまりの発話が、今回の本文の先頭に完全一致で現れた箇所を検出する。参照先と長さ、前の運びを明示的に受けるIDを記録する。検出結果は読み直しのための情報で、本文の編集や棄却は行わない。短い相づちや語句の言い換えは検出の対象外。

明示したローカルJSONワーカーを1回呼ぶ入口もある。ワーカーはUTF-8 JSONを標準入力から受け取り、返答JSONを標準出力に書く。Lunaなどの別セッションを使う場合も `request` と `submit` を共通に使える。

```powershell
python -X utf8 -B -m v5.spoken_harness advance --timeout 120 session.sqlite -- python local_worker.py
python -X utf8 -B -m v5.spoken_harness from-surface surface_receipt.json episode-id plan.json
python -X utf8 -B -m v5.spoken_harness compare comparison_input.json comparison.html
python -X utf8 -B -m unittest v5.tools.test_spoken_harness -v
```

`from-surface` は既存の `v5.memory_db.surface.render_surface` の返り値を受け取り、既存選択器の順序、記憶の確かさ、履歴を保持する。この入口の自動対応は保守的。元操作の `REPAIR` は不確かな回想として扱う。実際に何を言い直したかは原文の注釈で定義する。

## 発話の間に届いた入力

次の発話を始める前に、コメントや画面などの観測を添えられる。ファイルの項目は `id`、`kind`（`chat` または `observation`）、`provenance`（`observed` または `simulated`）、`text`、直前に受理した発話の `after_request_id`。次の生成が残っている間だけ、直前の実発話に入力を一件結び付けられる。

```powershell
python -X utf8 -B -m v5.spoken_harness record-event session.sqlite input.json
python -X utf8 -B -m v5.spoken_harness request session.sqlite --output next_with_event.json
```

`event_delivery` の既定値 `context` は入力を文脈として提示する。`reply_first` は、関係する入力を受けたときの短い返事を先に促す。入力の有無で次のリクエストIDが変わる。同じ入力IDと内容の再送は同じ記録として扱う。確定済みの発話はそのまま残る。比較HTMLでは受け付けた入力を応答の直前に表示し、模擬入力の表示を区別する。言いかけと言い直しで一続きの発話を作る途中の境界には入力を挿入しない。配信画面やサービスへの接続、発話中の割り込み、反応の意味の自動承認はこの入口の範囲外。

## 記憶と原文注釈の形式

- 記憶の `schema` は `spoken-turn-v1`。 `id`、`title`、`facts` を指定する。任意の `previous` は、直前に聞こえた発話の配列。 `boundaries` は記憶の不確かさや、補ってはいけない内容の配列。
- `facts` はIDから `text` と `status` への辞書。状態は `stated`、`qualified`、`provisional`。 知った経路が根拠から分かるときは、誰の話かを表す `standpoint` や確かさとは別に `knowledge_basis`（`firsthand` は本人の体験・観察、`reported` は他者から聞いたり読んだりした内容、`inferred` は本人の推測）を指定できる。発話回の事実にだけ付加し、値や指示本文は変更しない。独立して確認できる事実は別のIDに分ける。たとえば予定が詰まっている期間と、次に余裕ができそうだという見込みは別々の運びに置ける。必要なとき `qualifiers` と、表記揺れを許す文字列候補 `anchors` を設定できる。 `anchors` は文字片の確認に使う。
- 原文の `text` に、順序付きの `spans` を付ける。すべての span の `text` をつなげると原文に戻る。発話に採用する span には `id`、`move`、`facts` を追加する。 `move` は `open`、`say`、`recall`、`guess`、`repair`、`react`、`address`、`reflect`。 `after` は前に出た運びのID。 `split_before` は `after` が直前の区切りを指す場合に使う。
- 比較入力の `scenes` に、各場面の `title`、`note`、`reference`、`versions` を置く。 `reference` は `text` と任意のF/E/T/N `spans`。 `versions` は `label`、完了した `session` のパス、任意の区切りごとの `spans`。各色片に `class` と `text` を入れ、本文と連結が一致することを検査する。

本番の既定ルートへの採用は評価結果から判断する。セッションを再開する際は作成時と同じ実装を使う。
