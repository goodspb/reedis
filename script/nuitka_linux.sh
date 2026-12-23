#!/bin/bash
# Linux: builds ./build/Reedis.dist
set -euo pipefail

BUILD_PATH=./build

rm -rf $BUILD_PATH

python -m nuitka \
          --mode=app-dist \
          --enable-plugin=pyside6 \
          --linux-app-icon=./resource/icons/logo.png \
          --static-libpython=no \
          --output-dir=$BUILD_PATH \
          --assume-yes-for-download \
          Reedis.py
