# SubmitFlow v1.0

SubmitFlow は、Web制作やデザイン業務における「クライアント様からの素材・原稿提出」を効率化・管理するための、シンプルで自立型の管理システムです。

## 特徴

- **外部依存なし**: Python標準ライブラリと最小限のライブラリ（Bottle, Peewee, Jinja2, itsdangerous）で動作します。
- **CGI対応**: レンタルサーバーなどのCGI環境でも動作可能です。
- **セキュリティ**: 署名付きクッキー、CSRF対策、レート制限、セッション有効期限、パスワードポリシー、アップロード制限などを備えています。
- **管理機能**: 提出状況の可視化、ZIP一括ダウンロード、CSV/HTML書き出し、催促管理、担当者割当、文言カスタマイズ。

## 必要要件

- Python 3.7+
- SQLite3（標準搭載）
- 依存ライブラリ: `bottle`, `peewee`, `jinja2`, `itsdangerous`

## クイックスタート（開発用起動）

1. **リポジトリの準備**
   ```bash
   git clone https://github.com/monou-jp/SubmitFlow-OSS.git
   cd SubmitFlow-OSS
   ```

2. **ライブラリのインストール**
   ```bash
   pip install bottle peewee jinja2 itsdangerous
   ```

3. **設定の作成**
   `config.example.py` を `config.py` にコピーし、必要に応じて編集します。
   特に `SECRET_KEY` と `PASSWORD_SALT` は必ず独自の長い文字列に変更してください。

4. **初期化と管理者作成**
   ```bash
   python manage.py init-db
   python manage.py create-admin --username admin --display-name "管理者" --password "your_strong_password"
   ```
   ※パスワードは12文字以上である必要があります。

5. **サーバー起動**
   ```bash
   python index.py
   ```
   `http://localhost:8088` にアクセスしてください。

## CGIでの設置方法（例）

1. `data/` ディレクトリと `data/uploads/`, `data/logs/` ディレクトリに書き込み権限を付与します。
2. `dev.flag` を削除しCGIとして起動するように設定します。

## バックアップとリストア

### バックアップ
以下のコマンドを実行すると、`backups/` ディレクトリに日付ごとのDBとアップロードファイルのZIPが保存されます。
```bash
python manage.py backup
```

### リストア
バックアップディレクトリを指定して復元します（現在のデータは上書きされます）。
```bash
python manage.py restore --from backups/20260116_100000
```

## 主要なフロー

1. **管理者**: `staff/login` からログインし、クライアント企業、担当スタッフ、案件を作成します。
2. **スタッフ**: 案件内に「提出リクエスト（ロゴ、原稿など）」を作成します。
3. **クライアント**: 送信されたURLまたは `client/login` からログインし、素材をアップロードします。
4. **スタッフ**: 提出物を確認し、「承認」または「差し戻し（コメント付き）」を行います。
5. **完了**: 全素材が揃ったら、ZIPで一括ダウンロードして業務に使用します。

## セキュリティ上の注意点

- **公開範囲**: 重要な機密を扱う場合は、SSL(HTTPS)環境での運用を強く推奨します。
- **Config保護**: `config.py` は公開リポジトリに含めないでください。
- **バックアップ保護**: `backups/` ディレクトリは Web 経由でアクセスできない場所に配置するか、アクセス制限をかけてください。

## ライセンス
GNU Affero General Public License v3 (AGPL-3.0)
