#!/bin/bash
set -euo pipefail

BUILD_PATH=./build

rm -rf $BUILD_PATH

python -m nuitka \
          --standalone \
          --enable-plugin=pyside6 \
          --windows-icon-from-ico=./resource/icons/icons.ico \
          --output-dir=$BUILD_PATH \
          --assume-yes-for-download \
          --disable-console \
          Reedis.py
