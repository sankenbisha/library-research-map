# Library Research Map — 再構築版 v0.2
旧サイトの表示・コードが取得できなかったため、以前の相談内容から再構築した独立したプロトタイプです。実際の旧サイトと同一であることは保証できません。公開ホスティングへのデプロイは未実施です。v0.2ではRender向けの設定とパスワード付きの試験運用モードを追加しました。

## 起動
1. ZIPを展開し、Python 3 がある端末でフォルダを開く。
2. `python3 server.py` （Windowsでは `py server.py`）を実行する。
3. ブラウザで http://127.0.0.1:8765 を開く。

HTML単体でも開けます。OpenAlex APIはブラウザからの直接通信が許可される場合に利用できます。NDLサーチにはローカルサーバーが必要です。iPhoneではローカルHTMLの動作が制限されるため、PCでの起動を推奨します。

## OpenAlex APIキー
- https://openalex.org/settings/api から取得したキーを設定画面に入力、または `.env` に `OPENALEX_API_KEY=...` と記述します。設定画面で入力したキーは保存されません。
- `python3 request_key.py` でエージェント用の新しいキーを申請できます。認証メールのリンクを本人が開く必要があります。既存のエージェントキーがある場合は設定から失効させてから申請してください。既存の個人キーは変更する必要はありません。
- キーを公開HTMLやGitHubへコミットしないでください。`.env` は除外設定済みです。v0.2ではホスト運用時の認証と簡易利用量制限を追加しています。公開一般利用に向けては永続DB、利用者単位の認証、監査・キャッシュ等を別途設計してください。

## 使い方
- 研究者・文献管理：図書館員である根拠を確認して名簿登録。OpenAlexの著者検索でIDを調べ、文献候補を取得し、同定・所属・種別を確認して採用。
- NDLサーチ：タイトル・著者検索の結果を研究者に関連づけて候補に追加。出版年不明のレコードは年別集計対象外。
- 研究活動マップ：指定期間の発表者数、文献数、OpenAlex引用数、年別文献数、根拠文献一覧、CSV出力。
- OpenAlex分析：検索語、期間、言語、所属国、資料種別で検索。総件数と年別集計、文献リスト、CSV出力。
- 設定：JSONバックアップ・復元、架空デモ。名簿はブラウザに保存。共有DB・自動更新は未実装。

## 検証範囲
Python/JavaScriptの構文とローカル起動、集計ロジックの基本確認を実施。実行環境から外部サイトへの接続ができないため、OpenAlex・NDLの本番通信、キー発行、旧サイト比較は未検証。NDLのデータ提供元別の利用条件を確認してください。公開前に実データで動作検証・重複検証を行う必要があります。

## API資料
- https://help.openalex.org/api/authentication/
- https://help.openalex.org/api/filtering/
- https://ndlsearch.ndl.go.jp/help/api/specifications

## Renderへの試験公開（v0.2）
1. GitHubに専用のプライベートリポジトリ `library-research-map` を作成し、このフォルダのファイルをアップロードします。`.env` やAPIキーはアップロードしないでください。
2. RenderでGitHubを接続し、New → Blueprintからリポジトリを選択します。`render.yaml` に従いWeb Serviceが作成されます。無料プランを指定していますが、サービス作成画面で料金や条件を確認してください。
3. `OPENALEX_API_KEY` をRenderの秘密環境変数に入力します。キーを使用しない試験も可能です。サイトログイン用の `SITE_PASSWORD` はRenderが生成します。RenderのEnvironment画面で確認します。ユーザー名は `research` です。
4. デプロイ後、Renderが割り当てたHTTPS URLにアクセスし、認証、OpenAlex検索、NDL検索、CSV出力を確認します。

試験公開では全画面・APIをHTTP Basic認証で保護し、HTTPSを前提とします。ヘルスチェックだけは認証不要です。APIは単一プロセスで毎分30件、同時4件までの簡易制限を設けています。これはOpenAlexの課金上限を保証するものではありません。名簿・文献はブラウザごとに保存されるので、端末間で共有されません。公開データはまだ整備されていません。

### 自動テスト
`python -m unittest discover -s tests` で5件のテストを実行します。認証、ヘルスチェック、APIプロキシ（モック）、リクエスト制限、不正エンドポイントを確認します。実API通信は未検証です。

参考: https://render.com/docs/blueprint-spec

## v0.5
J-STAGE公式WebAPIのISSN・年・所属検索、50件単位の取得とDOIによるOpenAlex照合、CSV出力。DOI一致率は取得ページ内の照合済み記事が分母。JSTの利用規約を確認し、大量取得は行わない。外部APIの実通信は要確認。

## v0.7
NDLサーチを既定の文献調査起点に変更。雑誌記事索引(zassaku)またはAPI全提供対象を指定し、ISSN・題名・著者・キーワード・刊行年で検索。J-STAGE起点も維持。OpenAlex DOI照合と個別書誌確認、ISSN指定時のJ-STAGE API補完に対応。NDL SRU実通信は要検証。継続取得前にはNDLへの利用連絡を検討する。

## v0.8
NDL検索結果をブラウザ内の収集庫にページ単位で保存。識別子で重複を抑制し、著者表記の未同定グループを集計。収集庫・名簿は独立。CSV・JSONバックアップ、検索履歴、雑誌記事索引オンライン資料編を追加。サーバー永続化は未実装。

## v0.9
NDLの現在ページから最大3ページを手動収集（追加通信の間隔1.5秒、停止・ページ単位保存）。任意のSQLiteサーバースナップショット保存を追加。Render無料プランでは未設定のまま使用すること。永続ディスクを契約・マウントした場合のみ、既存の絶対パスをLRM_DATA_DIRに指定する。無料インスタンスの一時ファイルシステムを永続保存に使わない。認証済み・明示的な保存/復元、版番号の競合検知、全データJSON出力。自動同期や定期収集は未実装。

## v0.10
既存のNDL一括収集とSQLite保存を維持し、Neon PostgreSQLのHTTPS接続による永続保存を追加。Renderの環境変数 DATABASE_URL にNeonの接続文字列を設定すると、同じ「サーバー保存」画面から利用可能。未設定時は従来のブラウザ保存を継続。接続文字列をGitHubやHTMLに書かない。版番号で競合を防止。接続先の実通信は要確認。

## GitHub Pages migration
Static public demo in `docs/index.html` uses only previously curated publication metadata; no API keys or local research data. NDL collection and generated private working files should NOT be committed to this now-public repository without rights and publication review. Do not upload raw collection data, unverified author candidates, private information, or secrets to public Actions artifacts, caches, logs, or repository files. Use an existing access-controlled persistent store only after verifying authorization, cost constraints, and safe connectivity. If unavailable, stop private collection and publish only individually verified, permitted bibliographic facts. Temporary runner storage is not evidence of persistence. Existing Render files retained until migration is verified.
