#!/bin/bash
# Windows (Git Bash): builds ./build/Reedis.dist
set -euo pipefail

BUILD_PATH=./build

rm -rf $BUILD_PATH

python -m nuitka \
          --mode=app-dist \
          --enable-plugin=pyside6 \
          --include-data-files=./resource/icons/icon-512.png=resource/icons/icon-512.png \
          --windows-icon-from-ico=./resource/icons/icons.ico \
          --windows-console-mode=disable \
          --output-dir=$BUILD_PATH \
          --assume-yes-for-download \
          Reedis.py
