# Reedis

[![CI](https://github.com/goodspb/reedis/actions/workflows/ci.yml/badge.svg)](https://github.com/goodspb/reedis/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/goodspb/reedis)](https://github.com/goodspb/reedis/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/goodspb/reedis/total)](https://github.com/goodspb/reedis/releases)
[![Python](https://img.shields.io/badge/python-3.14-blue)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey)](https://github.com/goodspb/reedis/releases/latest)
[![License](https://img.shields.io/github/license/goodspb/reedis)](LICENSE)

[English](README.md) | [简体中文](README.zh-CN.md) | 日本語

<img src="./resource/icons/icon-512.png" alt="Reedis" width="128">

Django ユーザーのための Redis GUI クライアント

## 作った理由

Django で Web サービスを開発していて、キャッシュサーバーに Redis を使っています。

ところが、Redis に保存した内容はそのままでは読めません。Django がデータを `pickle` でシリアライズするからです。

そこで、自分のような Django ユーザー向けの Redis GUI を作ることにしました。

## 構成

主に `QT PySide6` + `SQLAlchemy` + `redis-py` で作られています。

## 対応している機能

![Reedis](./resource/screenshot/screenshot_reedis.png "Reedis メインウィンドウ")
![Reedis](./resource/screenshot/screenshot_reedis_02.png "Reedis の Redis 情報一覧")
![Reedis](./resource/screenshot/screenshot_reedis_03.png "Reedis コンテンツ管理")
![Reedis](./resource/screenshot/screenshot_reedis_04.png "Reedis 接続の編集")

1. Redis 接続の管理（追加・削除・編集・複製・検索・保存前のテスト）
2. 対応データ型：string、list、hash、set、zset、stream
3. キーの管理（追加・削除・名前変更）
4. 内容の管理（追加・削除・編集・コピー）
5. 文字列の内容を自動でデコード：pickle、JSON、msgpack と、zlib・gzip・lzma・lz4・zstd で圧縮された値。プレーンテキスト、JSON、pickle、MessagePack を手動で選ぶことも可能
6. 読み取り専用の接続：接続設定で「Readonly」にチェックを入れると、書き込みをすべて無効化
7. キーのツリー表示：`:` でキーをフォルダーにまとめる。「Tree」のチェックを外すと一覧表示
8. 複数のキーを一度に削除：Shift または Ctrl/Cmd で選択して右クリック
9. キーの検索：入力すると読み込み済みのキーをすぐに絞り込み、Return で db 全体を検索
10. Django のキャッシュキー：`KEY_PREFIX:version:key` を開くと、コードで使っているキー名を表示（コピー可）
    その名前から値を探すことも可能（メニュー Keys > Find Django Key…、Ctrl/Cmd+G）
11. Django のセッション：キャッシュ内のセッションに加え、一部の Redis セッションエンジンが保存する署名付き文字列もデコード
12. Django キャッシュの削除：メニュー Keys > Clear Django Cache… で、件数を確認してから特定の `KEY_PREFIX` やバージョンのキーを削除

## 開発

依存関係は [uv](https://docs.astral.sh/uv/) で管理しています（Python 3.14）。

対応 OS（PySide6 6.12）：macOS 14.4 以降（Apple シリコンと Intel）、glibc 2.34 以降の Linux
（Ubuntu 22.04 以降など）、Windows 10 以降（x64 / ARM64）。

```bash
uv sync                      # .venv を作成し、実行用と開発用の依存関係をインストール
uv run python Reedis.py      # アプリを起動
uv run pytest --cov          # テストを実行してカバレッジを表示
REEDIS_INTEGRATION=1 uv run pytest tests/integration   # 本物の TLS / Sentinel / Cluster サーバーでテスト
uv run ruff check . && uv run ruff format .   # リントとフォーマット
```

パッケージ作成（Nuitka）の依存関係は専用のグループに分けています：

```bash
uv sync --group build
uv run bash script/nuitka.sh           # macOS .app（dmg は script/create_dmg.sh で作成）
uv run bash script/nuitka_linux.sh     # Linux
uv run bash script/nuitka_windows.sh   # Windows（Git Bash）
```

設定は `~/.reedis/reedis.db` に保存されます。`REEDIS_HOME` で別のディレクトリを指定でき、
`REEDIS_SQL_ECHO=1` で SQL をログに出せます。スキーマの変更は `core/migrations.py` に書きます。

ログは stderr と `~/.reedis/logs/reedis.log`（1 MB ごとにローテーション、3 世代保存）に出力され、
捕捉されなかった例外や Qt の警告も含まれます。`REEDIS_LOG_LEVEL=DEBUG` で詳細が出ます。

統合テストは自分で `redis-server` プロセスを起動します（使い捨て証明書の TLS、マスター＋レプリカ＋
sentinel、3 ノードの Cluster、プロセス内 SSH サーバーの奥にあるパスワード・鍵ログイン用の Redis）。
そのため、PATH に TLS 対応の `redis-server` と `redis-cli` があれば、ほかには何もいりません。

CI は push と PR のたびに Linux / macOS / Windows でリントとテストを、Linux で統合テストを実行します。
`v*` タグを push すると、パッケージ（macOS の Apple シリコンと Intel、Linux、Windows）をビルドし、
GitHub Release として公開します。

## ロードマップ

Reedis は汎用 Redis クライアントのすべての機能を揃えることは目指していません。
Django が Redis に何を保存しているのかを理解する、小さなネイティブアプリを目指しています。

### 完了

- [x] macOS（Apple シリコンと Intel）、Linux、Windows のパッケージを GitHub Release で公開
- [x] 複数の接続を同時に開く
- [x] SSH トンネル（パスワードまたは秘密鍵）、SSL/TLS、Sentinel、Cluster への接続と、その統合テスト
- [x] 読み取り専用の接続：書き込みをすべて無効にし、本番サーバーで安全に使う
- [x] キーのツリー表示：`:` でキーをフォルダーにまとめる
- [x] 複数のキーを選んで一度に削除
- [x] 接続を保存する前にテスト
- [x] 保存した接続の複製と検索
- [x] Django のキャッシュキー（`KEY_PREFIX:version:key`）を認識し、コードで使っているキー名を表示
- [x] django-redis のシリアライザー（pickle、JSON、msgpack）と圧縮形式（zlib、lzma、lz4、zstd）を自動判別
- [x] `cache.get()` に渡すキー名で値を検索
- [x] Django のセッションデータをデコード
- [x] 確認のうえ、特定のプレフィックスやバージョンのキャッシュを削除

### いずれ

- [ ] コマンドコンソール（読み取り専用の接続では書き込みコマンドをブロック）
- [ ] ダークテーマ
- [ ] 大きなキーとメモリの分析
- [ ] スローログの表示
- [ ] キーのエクスポートとインポート
- [ ] 署名・公証済みの macOS アプリ、Homebrew cask と winget のパッケージ

## 謝辞

UI デザインは [AnotherRedisDesktopManager](https://github.com/qishibo/AnotherRedisDesktopManager) を参考にしています。

## ライセンス

LGPL
