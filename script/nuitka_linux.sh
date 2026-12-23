#!/bin/bash
# Linux: builds ./build/Reedis.dist
set -euo pipefail

BUILD_PATH=./build

rm -rf $BUILD_PATH

python -m nuitka \
          --mode=app-dist \
          --enable-plugin=pyside6 \
          --include-data-files=./resource/icons/icon-512.png=resource/icons/icon-512.png \
          --linux-app-icon=./resource/icons/icon-512.png \
          --static-libpython=no \
          --output-dir=$BUILD_PATH \
          --assume-yes-for-download \
          Reedis.py
