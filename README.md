# Reedis

[![CI](https://github.com/goodspb/reedis/actions/workflows/ci.yml/badge.svg)](https://github.com/goodspb/reedis/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/goodspb/reedis)](https://github.com/goodspb/reedis/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/goodspb/reedis/total)](https://github.com/goodspb/reedis/releases)
[![Python](https://img.shields.io/badge/python-3.14-blue)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey)](https://github.com/goodspb/reedis/releases/latest)
[![License](https://img.shields.io/github/license/goodspb/reedis)](LICENSE)

English | [简体中文](README.zh-CN.md) | [日本語](README.ja.md)

<img src="./resource/icons/icon-512.png" alt="Reedis" width="128">

Redis GUI for Django user

## Purpose

I am using Django to build a web service involving Redis as the cache server. 

But after saving the content into Redis, I can't easily read from the Redis string because Django serializes data with `pickle`. 

So I pop up with an idea to build a Redis GUI for a Django user like me.

## Structure

mainly with `QT Pyside6` + `SQLAlchemy` + `redis-py`

## Support Feature

![Reedis](./resource/screenshot/screenshot_reedis.png "Reedis Main Window")
![Reedis](./resource/screenshot/screenshot_reedis_02.png "Reedis redis info list")
![Reedis](./resource/screenshot/screenshot_reedis_03.png "Reedis Content Management")
![Reedis](./resource/screenshot/screenshot_reedis_04.png "Reedis Edit Connection")

1. Redis connection management (Add, Delete, Edit, Clone, Search, Test before saving)
2. Data type support: string, list, hash, set, zset, stream
3. Key management (Add, Delete, Rename)
4. Content management (Add, Delete, Edit, Copy)
5. String content decoded automatically: pickle, JSON and msgpack, also when compressed with zlib, gzip, lzma, lz4 or zstd;
   or choose plain text, JSON, pickle or MessagePack yourself
6. Read-only connections: tick "Readonly" on a connection to disable every write
7. Key tree: keys grouped by `:` into folders; untick "Tree" for a flat list
8. Delete several keys in one go: select them with Shift or Ctrl/Cmd, then right-click
9. Key search: typing filters the loaded keys at once, Return searches the whole db
10. Django cache keys: open `KEY_PREFIX:version:key` and see the key name your code uses, ready to copy
    (Keys > Find Django Key…, Ctrl/Cmd+G, finds a value by that name)
11. Django sessions: opens the signed session strings some Redis session engines store, not only cached sessions
12. Clear a Django cache: Keys > Clear Django Cache… deletes the keys of one `KEY_PREFIX` or version, after showing
    how many there are

## Development

Dependencies are managed with [uv](https://docs.astral.sh/uv/) (Python 3.14).

Supported systems (PySide6 6.12): macOS 14.4+ (Apple silicon & Intel), Linux with glibc 2.34+
(e.g. Ubuntu 22.04+), Windows 10+ (x64 / ARM64).

```bash
uv sync                      # create .venv with runtime + dev dependencies
uv run python Reedis.py      # launch the app
uv run pytest --cov          # run tests with coverage
REEDIS_INTEGRATION=1 uv run pytest tests/integration   # against real TLS / Sentinel / Cluster servers
uv run ruff check . && uv run ruff format .   # lint & format
```

Packaging (Nuitka) lives in its own dependency group:

```bash
uv sync --group build
uv run bash script/nuitka.sh           # macOS .app   (script/create_dmg.sh for the dmg)
uv run bash script/nuitka_linux.sh     # Linux
uv run bash script/nuitka_windows.sh   # Windows (Git Bash)
```

Settings live in `~/.reedis/reedis.db`; set `REEDIS_HOME` to use another directory,
and `REEDIS_SQL_ECHO=1` to log SQL. Schema changes go in `core/migrations.py`.

Logs go to stderr and `~/.reedis/logs/reedis.log` (rotated at 1 MB, 3 backups), uncaught
errors and Qt warnings included; set `REEDIS_LOG_LEVEL=DEBUG` for more detail.

The integration tests start their own `redis-server` processes (TLS with throwaway certificates,
a master + replica + sentinel, a 3-node cluster, a Redis behind an in-process SSH server for
password and key logins), so they need `redis-server` built with TLS and `redis-cli` on PATH, nothing else.

CI runs lint and tests on Linux / macOS / Windows, plus the integration tests on Linux, for every push and PR;
pushing a `v*` tag builds packages (macOS Apple silicon and Intel, Linux, Windows) and publishes them as a
GitHub Release.

## Roadmap

Reedis is not trying to match every feature of a general-purpose Redis client. It aims to be a small,
native app that understands what Django stores in Redis.

### Done

- [x] Packages for macOS (Apple silicon and Intel), Linux and Windows, published as GitHub Releases
- [x] Several connections open at the same time
- [x] SSH tunnel (password or private key), SSL/TLS, Sentinel and Cluster connections, with integration tests
- [x] Read-only connections: every write disabled, for production servers
- [x] Key tree view: group keys by `:` into folders
- [x] Select several keys and delete them in one go
- [x] Test a connection before saving it
- [x] Clone and search saved connections
- [x] Recognise Django cache keys (`KEY_PREFIX:version:key`) and show the key name your code uses
- [x] Detect django-redis serializers (pickle, JSON, msgpack) and compressors (zlib, lzma, lz4, zstd)
- [x] Look a value up by the key name passed to `cache.get()`
- [x] Decode Django session data
- [x] Clear the cache of one prefix or version, after confirmation

### Later

- [ ] Command console (blocks write commands on read-only connections)
- [ ] Dark theme
- [ ] Big-key and memory analysis
- [ ] Slow log viewer
- [ ] Export and import keys
- [ ] Signed and notarised macOS app; Homebrew cask and winget packages

## Thanks

GUI design inspire by [AnotherRedisDesktopManager](https://github.com/qishibo/AnotherRedisDesktopManager)

## LICENSE

LGPL
