# セキュリティポリシー

## 脆弱性の報告

SubmitFlow のセキュリティ上の問題を発見された場合は、**公開の Issue には書かず**、次のいずれかの方法で非公開にご連絡ください。

- GitHub の [Private vulnerability reporting](https://github.com/monou-jp/SubmitFlow-OSS/security/advisories/new)（推奨）
- 開発元 [門王 (monou.jp)](https://monou.jp) のお問い合わせ窓口

報告には、影響を受けるバージョン、再現手順、想定される影響を含めてください。確認後、修正版のリリースと合わせて公表します。

## サポート対象バージョン

| バージョン | サポート |
| --- | --- |
| 1.2.x | ✅ |
| 1.1.x | ✅（セキュリティ修正のみ） |
| 1.0.x | ❌（最新版へのアップデートを強く推奨します。下記参照） |

v1.0.x には、格納型 XSS、既定の `SECRET_KEY` のまま運用した場合のセッション偽造・リモートコード実行など、重大な問題があります。詳しくは [CHANGELOG.md](CHANGELOG.md) を参照してください。

## セキュリティ設計の概要

| 対策 | 内容 |
| --- | --- |
| XSS | Jinja2 の自動エスケープを有効化。改行の表示は CSS（`white-space: pre-wrap`）で行い、`safe` フィルターは使用しない。参考URLは `http(s)://` のみ許可 |
| CSRF | すべての POST（ログイン・ログアウトを含む）で Double Submit Cookie 方式のトークンを検証。Cookie は `SameSite=Lax` |
| セッション | itsdangerous で署名した JSON（pickle は不使用）を HttpOnly Cookie に保存。有効期限あり。パスワードを変更すると既存のセッションは無効になる |
| パスワード | PBKDF2-HMAC-SHA256（既定 600,000 回）、ユーザーごとのランダムソルト。ポリシー: 12文字以上・英大小文字と数字を含む。旧形式のハッシュはログイン時に自動で再ハッシュ |
| ブルートフォース | 同一 IP または同一ユーザー名で一定回数失敗するとログインを一時停止。存在しないユーザーでも同じ計算時間をかけてユーザー名の推測を防止 |
| 認可 | すべての画面・操作でロールと所属（クライアントは自組織のみ、担当者は設定により担当案件のみ）を確認 |
| アップロード | 拡張子の許可リスト、サイズ上限、推測不能なファイル名で保存、ダウンロードは常に添付ファイル扱い |
| 出力 | CSV の数式インジェクション対策、`Content-Disposition` のファイル名サニタイズ |
| CSP | 画面はインラインスクリプト・インラインスタイル・イベント属性を一切使わず、`script-src 'self'; style-src 'self'` などの厳格な Content-Security-Policy を送信。万一エスケープ漏れがあってもスクリプトは実行されない |
| HTTP ヘッダー | `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: same-origin`、ログイン後の画面は `Cache-Control: no-store` |
| リダイレクト | Referer を使う戻り先は同一サイトの特定パス配下のみ許可（オープンリダイレクト対策） |
| 起動時チェック | `SECRET_KEY` が未設定・既定値・短すぎる場合は起動しない |

## 本番運用チェックリスト

- [ ] HTTPS で公開している（HTTP から HTTPS へリダイレクトしている）
- [ ] `SECRET_KEY` が 32 文字以上のランダムな値である（`python manage.py init` で生成したもの）
- [ ] `DEBUG = False`、`DEMO_MODE = False`
- [ ] `config.py` と `data/` が Web から取得できない（CGI の場合は `.htaccess` を設置し、`/config.py` と `/data/app.db` にアクセスして 403/404 になることを確認）
- [ ] 可能であれば `DATA_DIR` を公開ディレクトリの外にしている
- [ ] リバースプロキシの背後で動かす場合のみ `TRUST_PROXY_HEADERS = True` にしている
- [ ] `BASE_URL` に正しい公開URLを設定している
- [ ] デモデータ（`manage.py seed`）を投入していない
- [ ] 定期バックアップを取得し、バックアップの保管場所のアクセス権を制限している
- [ ] 許可する拡張子（`ALLOWED_EXTENSIONS`）が業務に必要な最小限になっている
- [ ] 依存ライブラリを定期的に更新している（`pip install -U -r requirements.txt`）

## 既知の制限

- 提出ファイルのウイルススキャンは行いません。必要に応じてダウンロード後にスキャンしてください。
- 多要素認証には対応していません。
