#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
project="$PWD/.local/automation"
mkdir -p "$project"
cp tests/macos/WindowTests.swift "$project"
xcodegen generate --spec tests/macos/project.yml --project "$project"
args=(-project "$project/DownfynAutomation.xcodeproj" -scheme DownfynUI -destination 'platform=macOS' -derivedDataPath "$project/derived")
xcodebuild "${args[@]}" build-for-testing
python3 tests/macos/controller.py xcodebuild "${args[@]}" test-without-building -only-testing:DownfynUITests/WindowTests/testDownload
