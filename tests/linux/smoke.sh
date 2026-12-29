#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
# Keep the two backends mutually exclusive. Blood falls back to XCB if
# opening Wayland fails and DISPLAY is set.
unset DISPLAY WAYLAND_DISPLAY WAYLAND_SOCKET
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d)
weston --backend=headless-backend.so --socket=downfyn --idle-time=0 --no-config \
    --log="$XDG_RUNTIME_DIR/weston.log" &
compositor=$!
trap 'kill "$compositor" 2>/dev/null || true; wait "$compositor" || true' EXIT
for _ in {1..100}; do
    if [[ -S "$XDG_RUNTIME_DIR/downfyn" ]]; then break; fi
    kill -0 "$compositor"
    sleep 0.1
done
test -S "$XDG_RUNTIME_DIR/downfyn"
WAYLAND_DISPLAY=downfyn XDG_SESSION_TYPE=wayland python -m tools.qualify smoke
XDG_SESSION_TYPE=x11 xvfb-run -a python -m tools.qualify smoke
