# Changelog

このプロジェクトの主な変更点を記録します。書式は [Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) に準拠し、バージョン番号は [Semantic Versioning](https://semver.org/lang/ja/) に従います。

## [1.1.0] - 2026-12-22

セキュリティ修正を多数含むため、v1.0.x をお使いの方はアップデートを強く推奨します。

### Security

- **格納型 XSS を修正**: テンプレートの自動エスケープが無効だったため、クライアントが提出したテキストやファイル名、依頼の説明文などに含まれる HTML/JavaScript がスタッフ画面で実行される問題がありました。自動エスケープを有効にし、`|safe` の使用を廃止しました。
- **セッション Cookie を刷新**: Bottle の署名付き Cookie（内部で pickle を使用）をやめ、itsdangerous で署名した JSON に変更しました。v1.0 では `SECRET_KEY` が既定値のままだと、セッションの偽造やリモートコード実行が可能でした。
- **安全でない `SECRET_KEY` での起動を拒否**するようにしました。
- **パスワードハッシュ**を全ユーザー共通ソルトからユーザーごとのランダムソルトに変更し、反復回数を 600,000 回に引き上げました（既存ユーザーは次回ログイン時に自動移行）。
- パスワード変更時に、他の端末のセッションを無効にするようにしました。
- CSRF チェックが漏れていた操作（並び替え、スタッフの有効／無効切り替え）、ログイン、ログアウトに CSRF 対策を追加しました。ログアウトは POST に変更しました。
- Referer ヘッダーを使ったリダイレクトでのオープンリダイレクトを修正しました。
- 参考URLに `javascript:` などの URL を登録できる問題を修正しました。
- CSV 出力の数式インジェクション対策を追加しました。
- ステータス・ロール・種別・日付・組織 ID などの入力値の検証を追加しました。
- セキュリティ関連の HTTP ヘッダーを付与するようにしました。
- バックアップの既定の保存先を `backups/` から `data/backups/` に変更し、`data/` に Web アクセスを拒否する `.htaccess` を自動作成するようにしました。

### Fixed

- `python manage.py init-db` が `DEFAULT_ADMIN_USER` 未定義のエラーで失敗し、README の手順で起動できなかった問題を修正しました。
- 催促文面の提出URL（`/p/<id>`）がリンク切れだった問題を修正しました（`/client/requests/<id>` に変更、`BASE_URL` 設定を追加）。
- ZIP 一括ダウンロードで、複数選択したステータスのうち 1 つしか反映されなかった問題を修正しました。
- ZIP 一括ダウンロードの一時ファイルが削除されずに残る問題を修正しました。
- 担当者のみ閲覧可の設定で、担当者が作成した案件が作成者本人から見えなくなる問題を修正しました。
- スタッフ／クライアントユーザー作成時のエラー（パスワード不備・ユーザー名重複）が画面に表示されなかった問題を修正しました。
- ファイルを選択せずに提出できてしまう問題、確認済みの依頼に再提出できてしまう問題を修正しました。
- HTTP（非 HTTPS）でアクセスするとログインできない問題を修正しました（Cookie の Secure 属性を自動判定）。
- 表示文言の設定を空欄にしても初期値に戻せなかった問題を修正しました。
- デモデータのファイルが存在せずダウンロードできなかった問題を修正しました。

### Added

- 案件・提出依頼・クライアント組織の編集と削除（削除時は提出ファイルも削除）
- 案件の説明の登録・表示
- スタッフ・クライアントのパスワード変更画面（アカウント設定）
- スタッフによるクライアントユーザーのパスワード再設定、管理者によるスタッフのロール変更
- クライアントが自組織の提出ファイルを再ダウンロードする機能
- 管理コマンド: `init`（config.py と SECRET_KEY の自動生成）、`reset-password`、`check`、`runserver`、`seed`／`restore` の確認プロンプトと `--yes`
- `create-admin` のパスワード対話入力（`--password` 省略時）
- 環境変数（`SUBMITFLOW_*`）による設定
- WSGI エントリーポイント（`wsgi.py`）、Dockerfile、docker-compose.yml、CGI 用 `.htaccess.example`
- テスト（`tests/`）と GitHub Actions による CI
- ドキュメント（インストール、設定、運用、セキュリティ）

### Changed

- ファイル構成を変更し、アプリケーション本体を `submitflow/` パッケージに移動しました。
- CGI での実行を自動判定するようにし、`dev.flag` を廃止しました。
- 対話式の `setup.py` を廃止しました（`manage.py init` / `create-admin` を使用してください）。
- 依存ライブラリを `requirements.txt` に記載しました（Bottle は 0.13 以上が必要です）。

### v1.0 からのアップデート

1. `python manage.py backup` などで `data/` と `config.py` をバックアップします。
2. 新しいファイルで置き換えます。旧ファイル（ルート直下の `auth.py` `models.py` `routes_*.py` `seed_data.py` `setup.py` `tests.py` `dev.flag` と `templates/`）は削除してください。
3. `pip install -r requirements.txt`
4. 既存の `config.py` はそのまま使えますが、`SECRET_KEY` が既定値（`change-this-to-a-very-secret-string`）や 32 文字未満の場合は起動しません。新しい値を設定してください（全ユーザーが一度ログアウトされます）。`PASSWORD_SALT` は旧パスワードの移行判定に使われるため、しばらく残しておいてください。
5. `python manage.py init-db` を実行します（不足しているインデックスが作成されます。既存データは変更されません）。
6. `python manage.py check` で設定を確認します。
7. CGI で運用している場合は `.htaccess.example` を参考に `.htaccess` を更新してください。

## [1.0.1] - 2026-01-19

### Fixed

- デモモードの修正

## [1.0.0] - 2026-01-18

- 初回リリース

[1.1.0]: https://github.com/monou-jp/SubmitFlow-OSS/compare/v1.0.1...v1.1.0
[1.0.1]: https://github.com/monou-jp/SubmitFlow-OSS/releases/tag/v1.0.1
[1.0.0]: https://github.com/monou-jp/SubmitFlow-OSS/releases/tag/v1.0.0
