# インストールガイド

SubmitFlow は次のいずれかの方法で動かせます。

| 方法 | 向いている用途 |
| --- | --- |
| [1. 開発用サーバー](#1-開発用サーバーでローカルに試す) | 手元で試す・開発する |
| [2. Docker](#2-docker) | VPS やクラウドで手軽に運用する |
| [3. WSGI サーバー + リバースプロキシ](#3-wsgi-サーバー--リバースプロキシ) | VPS などでの本番運用 |
| [4. CGI（レンタルサーバー）](#4-cgiレンタルサーバー) | Python の CGI が使える共用レンタルサーバー |

どの方法でも、**本番運用では HTTPS を必ず有効にしてください**。ログイン情報や提出ファイルが平文で流れるのを防ぎ、Cookie に Secure 属性が付与されます。

---

## 共通: 必要なもの

- Python 3.10 以上（`python3 --version` で確認）
- pip
- 依存ライブラリ（`pip install -r requirements.txt`）

## 1. 開発用サーバーでローカルに試す

```bash
git clone https://github.com/monou-jp/SubmitFlow-OSS.git
cd SubmitFlow-OSS
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python manage.py init              # config.py 生成（SECRET_KEY 自動生成）+ DB 初期化
python manage.py create-admin --username admin --display-name "管理者"
python manage.py runserver         # http://127.0.0.1:8088/
```

- ポートや待ち受けアドレスは `python manage.py runserver --host 0.0.0.0 --port 8000` のように変更できます。
- `python index.py` でも同じ開発用サーバーが起動します。
- 開発用サーバー（wsgiref）は 1 リクエストずつしか処理できないため、本番運用には使わないでください。

## 2. Docker

リポジトリ直下で実行します。

```bash
# SECRET_KEY を .env に生成
python3 -c "import secrets; print('SUBMITFLOW_SECRET_KEY=' + secrets.token_urlsafe(48))" > .env
# 公開URLを設定する場合（催促文面のリンクに使われます）
echo "SUBMITFLOW_BASE_URL=https://submit.example.com" >> .env

docker compose up -d --build
docker compose exec submitflow python manage.py create-admin --username admin --display-name "管理者"
```

- アプリは waitress（マルチスレッドの WSGI サーバー）で 8088 番ポートを待ち受けます。
- データ（DB・アップロードファイル・ログ）は `/data`（ボリューム `submitflow-data`）に保存されます。
- HTTPS 化は、前段に nginx / Caddy / Traefik などのリバースプロキシを置いて行ってください。その場合は `.env` に `SUBMITFLOW_TRUST_PROXY_HEADERS=true` を追加します。
- バックアップ: `docker compose exec submitflow python manage.py backup`（`/data/backups/` に保存）

## 3. WSGI サーバー + リバースプロキシ

### 3-1. アプリの配置

```bash
sudo useradd --system --create-home --home-dir /opt/submitflow submitflow
sudo -u submitflow -H bash
cd /opt/submitflow
git clone https://github.com/monou-jp/SubmitFlow-OSS.git app
cd app
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt waitress
.venv/bin/python manage.py init
.venv/bin/python manage.py create-admin --username admin --display-name "管理者"
```

`config.py` を編集し、少なくとも次を設定します。

```python
BASE_URL = "https://submit.example.com"
TRUST_PROXY_HEADERS = True   # nginx の背後で動かすため
```

### 3-2. systemd サービス

`/etc/systemd/system/submitflow.service`:

```ini
[Unit]
Description=SubmitFlow
After=network.target

[Service]
User=submitflow
WorkingDirectory=/opt/submitflow/app
ExecStart=/opt/submitflow/app/.venv/bin/waitress-serve --listen=127.0.0.1:8088 wsgi:application
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now submitflow
```

gunicorn を使う場合は `gunicorn -w 2 -b 127.0.0.1:8088 wsgi:application` としてください（SQLite を使うため、ワーカー数は少なめを推奨します）。

### 3-3. nginx の設定例

```nginx
server {
    listen 443 ssl http2;
    server_name submit.example.com;

    ssl_certificate     /etc/letsencrypt/live/submit.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/submit.example.com/privkey.pem;

    # アップロード上限（MAX_UPLOAD_BYTES より少し大きく）
    client_max_body_size 12m;

    location / {
        proxy_pass http://127.0.0.1:8088;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}

server {
    listen 80;
    server_name submit.example.com;
    return 301 https://$host$request_uri;
}
```

## 4. CGI（レンタルサーバー）

Python 3.10 以上の CGI が使えるレンタルサーバーで動作します。

> **重要**: SubmitFlow はドメイン（またはサブドメイン）の**ルートに設置する前提**です（`https://submit.example.com/` のような形）。
> `https://example.com/submitflow/` のようなサブディレクトリへの設置には対応していません。

### 4-1. ファイルのアップロード

1. 依存ライブラリをインストールします。SSH が使える場合:
   ```bash
   python3 -m pip install --user -r requirements.txt
   ```
   SSH が使えない場合は、手元で `pip install -r requirements.txt --target lib` を実行し、作成された `lib/` を一緒にアップロードして、`index.py` の `sys.path.insert(...)` の次の行に
   `sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))` を追記してください。
2. 手元で `python manage.py init` を実行して `config.py` を作成します（`data/` はアップロード不要です。サーバー上で自動作成されます）。
3. 次のファイルとディレクトリを公開ディレクトリにアップロードします。
   - `index.py`, `config.py`, `submitflow/`（必要なら `lib/`）
   - `.htaccess.example` を `.htaccess` にリネームしたもの
4. パーミッションを設定します。
   - `index.py`: 755（実行権限）
   - `config.py`: 600 または 640
   - 設置ディレクトリ: サーバーの CGI 実行ユーザーが `data/` を作成できるよう書き込み権限が必要です（または事前に `data/` を作成して 755/707 などを設定）。
5. `index.py` の 1 行目（`#!/usr/bin/env python3`）を、サーバーの Python 3 のパスに合わせて変更します（例: `#!/usr/local/bin/python3`）。
6. ブラウザで設置した URL を開き、トップページが表示されることを確認します。

### 4-2. 管理者ユーザーの作成

SSH が使える場合は、サーバー上で `python3 manage.py create-admin --username admin --display-name "管理者"` を実行します（`manage.py` もアップロードしてください）。

SSH が使えない場合は、手元で `python manage.py init` と `create-admin` を実行し、作成された `data/app.db` をサーバーの `data/` にアップロードしてください（`config.py` も同じものを使用してください）。

### 4-3. セキュリティ上の注意

- `data/` には DB・提出ファイルが保存されます。SubmitFlow は `data/.htaccess`（アクセス拒否）を自動作成しますが、可能であれば `config.py` の `DATA_DIR` で**公開ディレクトリの外**を指定してください。
- `.htaccess` で `config.py` などへのアクセスが拒否されていることを、ブラウザで `https://<設置先>/config.py` と `https://<設置先>/data/app.db` を開いて確認してください（403 または 404 になれば OK）。
- Web サーバー側のリクエストサイズ上限（Apache の `LimitRequestBody` など）が `MAX_UPLOAD_BYTES` より小さいと、大きなファイルがアップロードできません。

---

## アップデート

1. `python manage.py backup` でバックアップを取ります。
2. 新しいバージョンのファイルで置き換えます（`config.py` と `data/` は残します）。
   ```bash
   git pull
   pip install -r requirements.txt
   ```
3. `python manage.py init-db`（不足しているテーブル・インデックスを作成します。既存データは変更されません）
4. `python manage.py check` で設定を確認します。
5. アプリを再起動します（CGI の場合は不要です）。

v1.0.x からのアップデートでは、ファイル構成やログアウト方法などが変わっています。[CHANGELOG.md](../CHANGELOG.md) の「v1.0 からのアップデート」を確認してください。
