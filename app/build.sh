#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
app="$PWD/dist/Pelican.app"
mkdir -p "$app/Contents/MacOS"
swiftc -target arm64-apple-macosx14.0 -parse-as-library app/Pelican.swift -o "$app/Contents/MacOS/Pelican"
resources="$app/Contents/Resources"
mkdir -p "$resources"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
icons="$tmp/Pelican.iconset"
mkdir "$icons"
for size in 16 32 128 256 512; do
    rsvg-convert -w "$size" app/Pelican.svg > "$icons/icon_${size}x${size}.png"
    rsvg-convert -w "$((size * 2))" app/Pelican.svg > "$icons/icon_${size}x${size}@2x.png"
done
iconutil -c icns "$icons" -o "$resources/PelicanMono.icns"
cp "$icons/icon_32x32@2x.png" "$resources/PelicanMono.png"
rsvg-convert -w 36 app/Menu.svg > "$resources/Menu.png"
rustc --edition 2021 -O app/pelican.rs -o "$app/Contents/MacOS/pelican-cli"
cp engine/{outline,fit,contour,run}.py engine/guide.txt "$resources/"
ln -sf Pelican.app/Contents/MacOS/pelican-cli dist/pelican
python3 - "$app" <<'PY'
from pathlib import Path
import plistlib, sys
(Path(sys.argv[1]) / "Contents/Info.plist").write_bytes(plistlib.dumps(dict(
    CFBundleName="Pelican", CFBundleIdentifier="eco.datadesk.pelican",
    CFBundleExecutable="Pelican", CFBundlePackageType="APPL",
    CFBundleIconFile="PelicanMono.icns", CFBundleDisplayName="Pelican", CFBundleVersion="4", LSUIElement=True)))
PY
codesign --force -s - "$app"
