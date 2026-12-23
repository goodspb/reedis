#!/bin/bash
set -euo pipefail

APP_NAME=Reedis.app
STAGING_PATH=./build/dmg-staging

# Stage only the .app: Nuitka also leaves Reedis.dist / Reedis.build in ./build.
rm -rf "$STAGING_PATH"
mkdir -p "$STAGING_PATH"
cp -R "./build/$APP_NAME" "$STAGING_PATH/"

# On CI (headless runner) skip the Finder/AppleScript window styling, which hangs without a GUI session.
create-dmg \
  ${CI:+--skip-jenkins} \
  --volname "Reedis Installer" \
  --background "./resource/background.png" \
  --window-pos 200 120 \
  --window-size 800 400 \
  --icon-size 100 \
  --icon "$APP_NAME" 200 190 \
  --hide-extension "$APP_NAME" \
  --app-drop-link 400 185 \
  "Reedis_Installer.dmg" \
  "$STAGING_PATH"
