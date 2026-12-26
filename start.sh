#!/bin/sh
# Starts barsheet's desk on a Mac or on Linux; start.bat does it on Windows. It serves http://127.0.0.1:8770/ on this computer only
# and opens it in the browser. Ctrl+C stops it. Extra arguments are passed through (such as --no-open or --port 8771).
cd "$(dirname "$0")" || exit 1
exec python3 scripts/film_production/desk/server.py --port 8770 "$@"
