#!/usr/bin/env sh
set -eu

cd "$(dirname "$0")"

echo "Starting Studio Agent Bridge on http://127.0.0.1:37641"
echo "Keep this terminal open while using Roblox Studio."
echo

if command -v python3 >/dev/null 2>&1; then
    python3 bridge/server.py
elif command -v python >/dev/null 2>&1; then
    python bridge/server.py
else
    echo "Python 3 was not found."
    echo "Install Python 3, then run this file again."
    exit 1
fi
