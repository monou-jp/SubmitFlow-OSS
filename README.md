# SubmitFlow

[![tests](https://github.com/monou-jp/SubmitFlow-OSS/actions/workflows/tests.yml/badge.svg)](https://github.com/monou-jp/SubmitFlow-OSS/actions/workflows/tests.yml)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)

SubmitFlow は、Web制作やデザイン業務などで発生する「クライアント様からの素材・原稿の提出」を、依頼・提出・確認・差し戻し・回収まで一元管理するための、軽量なセルフホスト型 Web アプリケーションです。

- 依頼側（制作担当者）は、案件ごとに「ロゴデータ」「代表挨拶文」などの提出依頼を作成します。
- クライアント様は専用ポータルにログインし、依頼ごとにファイルやテキストを提出します。
- 担当者は提出物を確認して「確認済み」または「差し戻し（コメント付き）」にし、揃った素材を ZIP で一括ダウンロードします。

| スタッフ: ダッシュボード | スタッフ: 提出物の確認 |
| --- | --- |
| ![ダッシュボード](docs/asset/img/ss_admin.png) | ![提出物の確認](docs/asset/img/ss_review.png) |
| **クライアント: 案件の提出状況** | **クライアント: 提出画面** |
| ![クライアントの案件画面](docs/asset/img/ss_client_project.png) | ![クライアントの提出画面](docs/asset/img/ss_client_item.png) |

## 主な機能

| 分類 | 機能 |
| --- | --- |
| ダッシュボード | 確認待ちの提出物・期限が迫っている依頼・案件の進み具合をひと目で把握 |
| 依頼管理 | 案件・提出依頼の作成／編集／削除、並び替え、期限、必須／任意、推奨形式、参考URL、内部メモ、案件の検索と絞り込み |
| 提出 | 「要対応」が先頭に並ぶクライアント画面、ドラッグ＆ドロップのアップロード（形式・サイズを送信前にチェック）、テキスト提出、再提出、提出履歴 |
| 確認 | ワンクリックで確認済み／コメント付きで修正依頼、提出・修正依頼・催促をまとめた履歴タイムライン |
| 催促 | 催促対象の一覧、催促文面の自動生成とコピー、催促履歴の記録 |
| 出力 | 最新提出物の ZIP 一括ダウンロード、CSV 出力（Excel 対応）、印刷用 HTML |
| ユーザー | 管理者／担当者の 2 ロール、担当案件の割り当て（担当外の案件を非表示にする設定あり）、クライアント組織とユーザー管理、パスワード変更・再設定 |
| 運用 | 表示文言のカスタマイズ、バックアップ／リストア、デモ（読み取り専用）モード |
| セキュリティ | CSRF 対策、XSS 対策（自動エスケープ＋厳格な Content-Security-Policy）、署名付きセッション、ログイン試行回数制限、パスワードポリシー、PBKDF2 によるパスワードハッシュ |
| 画面 | 外部 CDN に依存しない自前の CSS / JS、スマートフォン対応 |

## 動作環境

- Python 3.10 以上
- SQLite 3（Python に標準で同梱）
- 依存ライブラリ: [Bottle](https://bottlepy.org/), [peewee](https://docs.peewee-orm.com/), [Jinja2](https://jinja.palletsprojects.com/), [itsdangerous](https://itsdangerous.palletsprojects.com/)（`requirements.txt`）

開発用サーバー、レンタルサーバーなどの **CGI**、**WSGI サーバー**（waitress / gunicorn など）、**Docker** のいずれでも動作します。

## クイックスタート（ローカルで試す）

```bash
git clone https://github.com/monou-jp/SubmitFlow-OSS.git
cd SubmitFlow-OSS

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# config.py の生成（SECRET_KEY は自動生成されます）とデータベースの初期化
python manage.py init

# 管理者ユーザーの作成（パスワードは対話入力。12文字以上・英大文字/英小文字/数字を含む）
python manage.py create-admin --username admin --display-name "管理者"

# 開発用サーバーの起動
python manage.py runserver
```

ブラウザで <http://127.0.0.1:8088/> を開き、「制作ポータルへ」から作成した管理者でログインします。

### デモデータで試す

```bash
python manage.py seed      # ⚠ 既存のデータはすべて削除されます
```

| ポータル | ユーザー名 | パスワード |
| --- | --- | --- |
| 制作担当者（管理者） | `admin` | `admin_pass_1234` |
| 制作担当者（担当者） | `staff1` | `staff_pass_1234` |
| クライアント | `user1@example.com` | `user_pass_1234` |

デモデータのパスワードは公開されているため、本番環境では `seed` を実行しないでください。

### Docker で試す

```bash
python -c "import secrets; print('SUBMITFLOW_SECRET_KEY=' + secrets.token_urlsafe(48))" > .env
docker compose up -d
docker compose exec submitflow python manage.py create-admin --username admin --display-name "管理者"
```

<http://localhost:8088/> を開きます。データは Docker ボリューム `submitflow-data` に保存されます。

## 使い方の流れ

1. **管理者**が「クライアント管理」でクライアント組織と、その組織のログインユーザーを作成します。
2. 「案件管理」で案件を作成し、案件詳細から**提出依頼**（素材名・説明・種別・期限など）を追加します。
3. **クライアント様**に `/client/login` のURLとログイン情報を伝えます。クライアント様は依頼ごとにファイルまたはテキストを提出します。
4. **担当者**はダッシュボードの「確認待ちの提出物」から提出物を開き、「問題なし（確認済みにする）」または「修正を依頼する」を選びます。修正依頼のコメントはクライアント様の画面に表示されます。
5. 期限が近い・過ぎた依頼は「催促」画面に表示されます。催促文面をコピーしてメール等で送り、「催促済みにする」を押すと履歴に残ります。
6. 素材が揃ったら、案件画面の「ZIP で一括ダウンロード」で回収します。

詳しくは [運用ガイド](docs/usage.md) を参照してください。

## ドキュメント

| ドキュメント | 内容 |
| --- | --- |
| [docs/installation.md](docs/installation.md) | インストールと本番環境への設置（CGI / WSGI + リバースプロキシ / Docker）、アップデート手順 |
| [docs/configuration.md](docs/configuration.md) | 設定項目と環境変数の一覧 |
| [docs/usage.md](docs/usage.md) | 画面ごとの使い方、権限、管理コマンド、バックアップ |
| [SECURITY.md](SECURITY.md) | 脆弱性の報告方法、セキュリティ設計、本番運用チェックリスト |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 開発環境とテストの実行方法 |
| [CHANGELOG.md](CHANGELOG.md) | 変更履歴（v1.0 からのアップデート時の注意を含む） |

## ディレクトリ構成

```
SubmitFlow-OSS/
├── index.py              # エントリーポイント（CGI / 開発用サーバー）
├── wsgi.py               # WSGI サーバー用エントリーポイント
├── manage.py             # 管理コマンド（初期化・ユーザー作成・バックアップなど）
├── config.example.py     # 設定ファイルの雛形（config.py にコピーして使う）
├── requirements.txt
├── submitflow/           # アプリケーション本体
│   ├── app.py            #   アプリの組み立て・エラーハンドラー・セキュリティヘッダー
│   ├── settings.py       #   設定の既定値と読み込み（config.py / 環境変数）
│   ├── models.py         #   データモデル（peewee / SQLite）
│   ├── auth.py           #   認証・セッション・CSRF・権限
│   ├── web.py            #   ルーティング共通のヘルパー
│   ├── routes_staff.py   #   制作担当者向け画面（/staff/）
│   ├── routes_client.py  #   クライアント向け画面（/client/）
│   ├── seed.py           #   デモデータ
│   ├── templates/        #   Jinja2 テンプレート（_macros.html に共通部品）
│   └── static/           #   CSS / JavaScript / アイコン
├── tests/                # テスト（python -m unittest discover -s tests -t tests）
├── docs/                 # ドキュメントと紹介ページ（GitHub Pages）
└── data/                 # 実行時に作成：DB・アップロードファイル・ログ・バックアップ（Git 管理外）
```

## ライセンス

[GNU Affero General Public License v3.0](LICENSE)

SubmitFlow を改変してネットワーク経由でサービスとして提供する場合は、AGPL-3.0 に従い、利用者に対して改変後のソースコードを入手できるようにする必要があります。

導入支援・カスタマイズのご相談は [門王 (monou.jp)](https://monou.jp) までお問い合わせください。
