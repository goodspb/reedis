# Reedis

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

1. Redis connection management (Add, Delete, Edit)
2. Data type support: string, list, hash, set, zset, stream
3. Key management (Add, Delete, Rename)
4. Content management (Add, Delete, Edit, Copy)
5. String content format: raw string, Json, Django pickle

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

## TODO List

- [x] Build package for Windows and Linux
- [x] Support open multi connections at some time
- [ ] Add more basic setting 
- [ ] GUI upgrade ( maybe add theme? )
- [ ] TBD

## Thanks

GUI design inspire by [AnotherRedisDesktopManager](https://github.com/qishibo/AnotherRedisDesktopManager)

## LICENSE

LGPL
