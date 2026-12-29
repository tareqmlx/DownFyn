#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
case "${1:-}" in
  ""|testInstalledUpgrade|testManager|testBatch|testIntegrity|testChecklist|testCloseWhilePending|testDownload|testResizeAndScroll) ;;
  *) echo "Unknown WindowTests case" >&2; exit 2 ;;
esac
project="$PWD/.local/automation"
mkdir -p "$project"
cp tests/macos/WindowTests.swift "$project"
xcodegen generate --spec tests/macos/project.yml --project "$project"
args=(-project "$project/DownfynAutomation.xcodeproj" -scheme DownfynUI -destination 'platform=macOS' -derivedDataPath "$project/derived")
xcodebuild "${args[@]}" build-for-testing
python3 tests/macos/controller.py xcodebuild "${args[@]}" test-without-building "-only-testing:DownfynUITests/WindowTests${1:+/$1}"
