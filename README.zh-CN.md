# Reedis

[![CI](https://github.com/goodspb/reedis/actions/workflows/ci.yml/badge.svg)](https://github.com/goodspb/reedis/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/goodspb/reedis)](https://github.com/goodspb/reedis/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/goodspb/reedis/total)](https://github.com/goodspb/reedis/releases)
[![Python](https://img.shields.io/badge/python-3.14-blue)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey)](https://github.com/goodspb/reedis/releases/latest)
[![License](https://img.shields.io/github/license/goodspb/reedis)](LICENSE)

[English](README.md) | 简体中文 | [日本語](README.ja.md)

<img src="./resource/icons/icon-512.png" alt="Reedis" width="128">

为 Django 开发者打造的 Redis 图形客户端

## 初衷

我在用 Django 开发一个 Web 服务，用 Redis 做缓存服务器。

但内容存进 Redis 之后，我没法直接读懂里面的字符串，因为 Django 会用 `pickle` 序列化数据。

所以我想到为像我这样的 Django 开发者做一个 Redis 图形客户端。

## 技术栈

主要使用 `QT PySide6` + `SQLAlchemy` + `redis-py`

## 已支持的功能

![Reedis](./resource/screenshot/screenshot_reedis.png "Reedis 主窗口")
![Reedis](./resource/screenshot/screenshot_reedis_02.png "Reedis 的 Redis 信息列表")
![Reedis](./resource/screenshot/screenshot_reedis_03.png "Reedis 内容管理")
![Reedis](./resource/screenshot/screenshot_reedis_04.png "Reedis 编辑连接")

1. Redis 连接管理（新增、删除、编辑、复制、搜索、保存前测试）
2. 支持的数据类型：string、list、hash、set、zset、stream
3. key 管理（新增、删除、重命名）
4. 内容管理（新增、删除、编辑、复制）
5. 自动解码字符串内容：pickle、JSON、msgpack，以及用 zlib、gzip、lzma、lz4、zstd 压缩过的值；也可手动选择纯文本、JSON、pickle 或 MessagePack
6. 只读连接：在连接设置中勾选“Readonly”，即可禁用所有写操作
7. key 树形视图：按 `:` 把 key 分组成文件夹；取消勾选“Tree”则显示平铺列表
8. 一次删除多个 key：用 Shift 或 Ctrl/Cmd 选中后点右键
9. 搜索 key：输入时即时过滤已加载的 key，按回车搜索整个 db
10. Django cache key：打开 `KEY_PREFIX:version:key` 时显示代码里使用的 key 名，可直接复制
    也可以反过来用这个名字查找值（菜单 Keys > Find Django Key…，Ctrl/Cmd+G）
11. Django session：除了缓存里的 session，也能解码某些 Redis session 引擎保存的签名字符串
12. 清除 Django 缓存：菜单 Keys > Clear Django Cache… 先显示匹配的 key 数量，确认后删除某个 `KEY_PREFIX` 或版本的 key

## 开发

依赖用 [uv](https://docs.astral.sh/uv/) 管理（Python 3.14）。

支持的系统（PySide6 6.12）：macOS 14.4+（Apple 芯片和 Intel）、glibc 2.34+ 的 Linux
（例如 Ubuntu 22.04+）、Windows 10+（x64 / ARM64）。

```bash
uv sync                      # 创建 .venv，安装运行和开发依赖
uv run python Reedis.py      # 启动 app
uv run pytest --cov          # 运行测试并统计覆盖率
REEDIS_INTEGRATION=1 uv run pytest tests/integration   # 针对真实的 TLS / Sentinel / Cluster 服务器测试
uv run ruff check . && uv run ruff format .   # 代码检查和格式化
```

打包（Nuitka）的依赖放在单独的依赖组里：

```bash
uv sync --group build
uv run bash script/nuitka.sh           # macOS .app（用 script/create_dmg.sh 生成 dmg）
uv run bash script/nuitka_linux.sh     # Linux
uv run bash script/nuitka_windows.sh   # Windows（Git Bash）
```

设置保存在 `~/.reedis/reedis.db`；设置 `REEDIS_HOME` 可以换一个目录，
设置 `REEDIS_SQL_ECHO=1` 可以记录 SQL。数据库结构的变更写在 `core/migrations.py`。

日志输出到 stderr 和 `~/.reedis/logs/reedis.log`（每 1 MB 轮转一次，保留 3 份），
包括未捕获的异常和 Qt 警告；设置 `REEDIS_LOG_LEVEL=DEBUG` 可以看到更多细节。

集成测试会自己启动 `redis-server` 进程（使用临时证书的 TLS、一主一从加一个 sentinel、
3 节点 Cluster，以及一个藏在进程内 SSH 服务器后面、支持密码和私钥登录的 Redis），
所以只需要 PATH 里有支持 TLS 的 `redis-server` 和 `redis-cli`，不需要其他东西。

每次 push 和 PR，CI 都会在 Linux / macOS / Windows 上运行代码检查和测试，并在 Linux 上运行集成测试；
推送 `v*` tag 会打包（macOS Apple 芯片和 Intel、Linux、Windows），并发布为 GitHub Release。

## 路线图

Reedis 不打算追上通用 Redis 客户端的全部功能，而是想做一个小巧的原生 app，
并且懂 Django 在 Redis 里存了什么。

### 已完成

- [x] macOS（Apple 芯片和 Intel）、Linux、Windows 安装包，发布为 GitHub Release
- [x] 同时打开多个连接
- [x] SSH 隧道（密码或私钥）、SSL/TLS、Sentinel 和 Cluster 连接，并有集成测试
- [x] 只读连接：禁用所有写操作，用于生产服务器
- [x] key 树形视图：按 `:` 把 key 分组成文件夹
- [x] 选中多个 key 一次删除
- [x] 保存连接前先测试能否连上
- [x] 复制和搜索已保存的连接
- [x] 识别 Django cache key（`KEY_PREFIX:version:key`），显示代码里使用的 key 名
- [x] 自动识别 django-redis 的序列化格式（pickle、JSON、msgpack）和压缩格式（zlib、lzma、lz4、zstd）
- [x] 用传给 `cache.get()` 的 key 名查找值
- [x] 解码 Django session 数据
- [x] 确认后清除某个前缀或版本的缓存

### 以后

- [ ] 命令终端（只读连接上会拦截写命令）
- [ ] 深色主题
- [ ] 大 key 和内存分析
- [ ] 慢日志查看
- [ ] 导出和导入 key
- [ ] 签名并公证的 macOS app；Homebrew cask 和 winget 安装包

## 致谢

界面设计受 [AnotherRedisDesktopManager](https://github.com/qishibo/AnotherRedisDesktopManager) 启发

## 许可证

LGPL
