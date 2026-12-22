# 設定リファレンス

設定は次の順に読み込まれ、後のものが優先されます。

1. `submitflow/settings.py` に書かれた既定値
2. プロジェクト直下の `config.py`（環境変数 `SUBMITFLOW_CONFIG` で別のパスを指定できます）
3. `SUBMITFLOW_` で始まる環境変数（例: `SUBMITFLOW_SECRET_KEY`）

`config.py` は `python manage.py init` で `config.example.py` から生成されます。書いた項目だけが既定値を上書きするので、変更したい項目だけを記述してください。設定内容は `python manage.py check` で確認できます。

> `config.py` には `SECRET_KEY` が含まれます。Git にコミットしたり、Web からダウンロードできる状態にしたりしないでください。

## セキュリティ

| 項目 | 既定値 | 環境変数 | 説明 |
| --- | --- | --- | --- |
| `SECRET_KEY` | なし（**必須**） | ○ | セッション Cookie の署名に使う秘密鍵。32 文字以上のランダムな文字列。未設定・短すぎる場合は起動を拒否します（`DEBUG = True` のときを除く）。変更すると全ユーザーがログアウトされます。 |
| `SESSION_LIFETIME` | `28800`（8時間） | ○ | ログイン状態の有効期間（秒） |
| `SESSION_COOKIE_SECURE` | `None` | | Cookie の Secure 属性。`None` は HTTPS でアクセスされたときだけ付与。`True` で常に付与 |
| `LOGIN_LIMIT_ATTEMPTS` | `5` | ○ | 同一 IP アドレスまたは同一ユーザー名でのログイン失敗の許容回数 |
| `LOGIN_LIMIT_WINDOW` | `900`（15分） | ○ | 失敗回数を数える期間（秒）。上限に達するとこの期間ログインできなくなります |
| `PASSWORD_MIN_LENGTH` | `12` | | パスワードの最小文字数（英大文字・英小文字・数字を含むことも必須） |
| `PBKDF2_ITERATIONS` | `600000` | ○ | パスワードハッシュの反復回数。値を上げると、次回ログイン時に自動で再ハッシュされます |
| `TRUST_PROXY_HEADERS` | `False` | ○ | `True` にすると `X-Forwarded-For` / `X-Forwarded-Proto` を信頼します。リバースプロキシの背後で動かす場合のみ `True` にしてください（直接公開している環境で `True` にすると、IP アドレスを偽装してログイン試行回数制限を回避される恐れがあります） |

## URL・パス

| 項目 | 既定値 | 環境変数 | 説明 |
| --- | --- | --- | --- |
| `BASE_URL` | `""` | ○ | 公開URL（例: `https://submit.example.com`）。催促文面の提出URLに使われます。未設定の場合はアクセス中のURLから推測します |
| `DATA_DIR` | `<プロジェクト>/data` | ○ | 実行時データの保存先。以下のパスの基準になります |
| `DB_PATH` | `DATA_DIR/app.db` | ○ | SQLite データベースファイル |
| `UPLOAD_DIR` | `DATA_DIR/uploads` | ○ | 提出ファイルの保存先 |
| `LOG_DIR` / `LOG_PATH` | `DATA_DIR/logs` / `LOG_DIR/app.log` | ○ | アプリケーションログ |
| `BACKUP_DIR` | `DATA_DIR/backups` | ○ | `manage.py backup` の保存先 |

## アップロード

| 項目 | 既定値 | 環境変数 | 説明 |
| --- | --- | --- | --- |
| `MAX_UPLOAD_BYTES` | `10485760`（10MB） | ○ | 1 ファイルの最大サイズ（バイト） |
| `MAX_TEXT_LENGTH` | `50000` | ○ | テキスト提出・補足メッセージの最大文字数 |
| `ALLOWED_EXTENSIONS` | 下記参照 | | アップロードを許可する拡張子。種別ごとに分かれていますが、どの種別の依頼でもすべての拡張子を受け付けます |

```python
ALLOWED_EXTENSIONS = {
    'image': ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg'],
    'pdf': ['.pdf'],
    'text': ['.txt', '.md', '.csv'],
    'other': ['.zip', '.7z', '.rar', '.docx', '.xlsx', '.pptx', '.ai', '.psd', '.eps'],
}
```

提出ファイルは推測できないランダムな名前で保存され、ダウンロード時は常に添付ファイル（`Content-Disposition: attachment`）として送信されます。`.html` や `.js`、実行ファイルなどは許可しないことを推奨します。

## 動作モード・権限

| 項目 | 既定値 | 環境変数 | 説明 |
| --- | --- | --- | --- |
| `DEBUG` | `False` | ○ | 開発用。エラー詳細の表示と自動リロードを有効にします。**本番では必ず `False`** |
| `DEMO_MODE` | `False` | ○ | 読み取り専用のデモサイトとして動作します（ログイン・ログアウト以外の POST を拒否） |
| `RESTRICT_STAFF_TO_ASSIGNED_PROJECTS` | `False` | ○ | `True` にすると、担当者（staff_member）は自分が割り当てられた案件だけを閲覧・操作できます。担当者が作成した案件には作成者が自動で割り当てられます |

## 表示・催促

| 項目 | 既定値 | 環境変数 | 説明 |
| --- | --- | --- | --- |
| `UI_LABELS` | 「提出依頼一覧」「必須」など | | 画面の文言の初期値。スタッフ画面の「表示設定」から上書きできます |
| `REMIND_SOON_DAYS` | `3` | ○ | 「期限間近」と判定する日数 |
| `REMINDER_TEMPLATE_TEXT` | 催促文の雛形 | | 催促文面。`{project_name}` `{client_name}` `{request_title}` `{due_date}` `{submit_url}` を差し込めます |

## 開発用サーバー

| 項目 | 既定値 | 環境変数 | 説明 |
| --- | --- | --- | --- |
| `DEV_HOST` | `127.0.0.1` | ○ | `python index.py` / `manage.py runserver` の待ち受けアドレス |
| `DEV_PORT` | `8088` | ○ | 同ポート番号 |

## 環境変数の書き方

真偽値は `1` / `true` / `yes` / `on`（大文字小文字は区別しません）が真、それ以外は偽として扱われます。

```bash
export SUBMITFLOW_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
export SUBMITFLOW_DATA_DIR=/var/lib/submitflow
export SUBMITFLOW_BASE_URL=https://submit.example.com
export SUBMITFLOW_TRUST_PROXY_HEADERS=true
```
