#!/bin/bash
# macOS: builds ./build/Reedis.app (then script/create_dmg.sh for the installer).
set -euo pipefail

APP_NAME=Reedis
BUILD_PATH=./build

rm -rf $BUILD_PATH

python -m nuitka \
          --mode=app-dist \
          --enable-plugin=pyside6 \
          --include-data-files=./resource/icons/icon-512.png=resource/icons/icon-512.png \
          --macos-app-name=$APP_NAME \
          --macos-app-icon=./resource/icons/icons.icns \
          --macos-app-mode=gui \
          --output-dir=$BUILD_PATH \
          --assume-yes-for-download \
          Reedis.py
