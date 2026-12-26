#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
bundle="$stage/PaperLens.app/Contents"
mkdir -p "$bundle/MacOS"
cp -X paperlens/macos/Info.plist "$bundle/"
xcrun swiftc -O -target "$(uname -m)-apple-macos12.0" paperlens/macos/main.swift -o "$bundle/MacOS/PaperLens"
codesign --force --sign - "$stage/PaperLens.app"
codesign --verify --strict "$stage/PaperLens.app"
ditto --norsrc "$stage/PaperLens.app" PaperLens.app
