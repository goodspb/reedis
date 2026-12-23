#!/bin/bash
set -euo pipefail

APP_NAME=Reedis

BUILD_PATH=./build

rm -rf $BUILD_PATH

python -m nuitka \
          --standalone \
          --enable-plugin=pyside6\
          --linux-icon=./resource/icons/icons.ico\
          --output-dir=$BUILD_PATH\
          --assume-yes-for-download \
          --disable-console \
          --static-libpython=no \
          Reedis.py

