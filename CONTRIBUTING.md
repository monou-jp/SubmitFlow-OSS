# コントリビューションガイド

SubmitFlow への Issue・Pull Request を歓迎します。

## 開発環境

```bash
git clone https://github.com/monou-jp/SubmitFlow-OSS.git
cd SubmitFlow-OSS
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python manage.py init
python manage.py seed --yes      # デモデータ（admin / admin_pass_1234）
```

開発中は `config.py` で `DEBUG = True` にすると、テンプレートやコードの変更が自動で反映されます。

```bash
python manage.py runserver
```

## テスト

```bash
python -m unittest discover -s tests -t tests -v
```

- テストは一時ディレクトリに DB を作成するため、開発用の `data/` には影響しません。
- 外部ライブラリなしで動く簡易 WSGI テストクライアント（`tests/helpers.py`）を使っています。
- 機能追加やバグ修正の際は、可能な範囲でテストを追加してください。

## コードの方針

- 依存ライブラリは最小限に保ちます（CGI 環境で動作することを重視しています）。新しい依存を追加する場合は Issue で相談してください。
- 設定値は `from submitflow import settings` として、実行時に `settings.XXX` で参照します（テストで差し替えられるようにするため）。
- テンプレートは自動エスケープが有効です。`|safe` や `Markup` は使わないでください（例外は `_macros.html` の固定のアイコン定義のみ）。
- Content-Security-Policy を厳格にしているため、テンプレートに `<script>` の中身・`style` 属性・`<style>` 要素・`onclick` などのイベント属性を書かないでください。
  見た目は `submitflow/static/app.css` のクラスで、振る舞いは `submitflow/static/app.js` の data 属性（`data-dialog-open`、`data-confirm`、`data-copy` など）で指定します。テスト（`TestUI`）がこれを検査します。
- アイコン・ステータスバッジ・期限表示・進捗バー・空状態などの共通部品は `submitflow/templates/_macros.html` にあります。
- 状態を変更する操作はすべて POST にし、`check_csrf()` を呼んでください。
- スタッフ向けの操作では `get_project_or_403()` / `get_request_or_403()` などで権限を確認してください。クライアント向けでは自組織のデータかどうかを必ず確認してください。

## Pull Request

1. `main` から作業ブランチを作成します。
2. 変更内容と理由、動作確認の方法を PR に記載してください。
3. テストが通ることを確認してください（GitHub Actions でも実行されます）。
4. ユーザーに影響のある変更は `CHANGELOG.md` の Unreleased に追記してください。

セキュリティ上の問題は Issue ではなく [SECURITY.md](SECURITY.md) の方法で報告してください。

## ライセンス

コントリビュートいただいたコードは、本プロジェクトと同じ [AGPL-3.0](LICENSE) でライセンスされます。
