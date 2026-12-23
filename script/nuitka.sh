#!/bin/bash
# macOS: builds ./build/Reedis.app (then script/create_dmg.sh for the installer).
set -euo pipefail

APP_NAME=Reedis
BUILD_PATH=./build
# Qt 6.12's own floor. Written to Info.plist, so older macOS says "needs a newer macOS" up front.
MACOS_MIN_VERSION=14.4

rm -rf $BUILD_PATH

python -m nuitka \
          --mode=app-dist \
          --enable-plugin=pyside6 \
          --include-data-files=./resource/icons/icon-512.png=resource/icons/icon-512.png \
          --macos-app-name=$APP_NAME \
          --macos-app-icon=./resource/icons/icons.icns \
          --macos-app-mode=gui \
          --macos-app-macos-min-version=$MACOS_MIN_VERSION \
          --output-dir=$BUILD_PATH \
          --assume-yes-for-download \
          Reedis.py
