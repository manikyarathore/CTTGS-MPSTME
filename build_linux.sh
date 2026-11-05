#!/usr/bin/env bash
# Builds the offline app for Linux into dist/TimetableGenerator/
set -e
cd "$(dirname "$0")"
if command -v npm >/dev/null; then (cd admin && npm ci && npm run build); fi   # admin panel (prebuilt copy is in app/static/admin)
python3 -m pip install -r requirements-dev.txt
pyinstaller --noconfirm --clean timetable.spec
echo "Run: ./dist/TimetableGenerator/TimetableGenerator"
