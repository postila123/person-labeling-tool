#!/bin/bash
# Builds "dist/Person Labeling Tool.app" and a zip to share with labelers.
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt -r requirements-build.txt
.venv/bin/pyinstaller --noconfirm --clean --windowed --name "Person Labeling Tool" \
  --osx-bundle-identifier com.personlabel.tool \
  --distpath dist --workpath build --specpath build app.py
rm -f "dist/Person Labeling Tool-mac.zip"
ditto -c -k --keepParent "dist/Person Labeling Tool.app" "dist/Person Labeling Tool-mac.zip"
echo "Done: dist/Person Labeling Tool-mac.zip"
