#!/bin/bash
# cam.sh - take a photo of the panel with a Mac camera (default: the Logitech C270 USB webcam).
#
#   tools/cam.sh list
#   tools/cam.sh OUT.png [snap options]     e.g. tools/cam.sh /tmp/p.png --crop 370,65,170,170 --scale 4
#
# Builds tools/snap.swift into tools/build/PanelCam.app (git-ignored) when the source is newer, then runs it with
# `open`, so macOS asks for camera permission for PanelCam itself. The first run (and the first after each rebuild)
# shows the permission prompt. See snap.swift for the options.
set -e
here=$(cd "$(dirname "$0")" && pwd)
app=$here/build/PanelCam.app
bin=$app/Contents/MacOS/PanelCam

if [ ! -x "$bin" ] || [ "$here/snap.swift" -nt "$bin" ]; then
    mkdir -p "$app/Contents/MacOS"
    swiftc -swift-version 5 -O "$here/snap.swift" -o "$bin"
    cat > "$app/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>dev.local.panelcam</string>
<key>CFBundleName</key><string>PanelCam</string>
<key>CFBundleExecutable</key><string>PanelCam</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
<key>LSUIElement</key><true/>
<key>NSCameraUsageDescription</key><string>PanelCam photographs the e-paper panel while it is being debugged.</string>
</dict></plist>
EOF
    codesign -s - --force "$app" >/dev/null 2>&1
fi

[ $# -ge 1 ] || { echo "usage: $0 list | OUT.png [options]" >&2; exit 2; }
out=$1; shift
if [ "$out" != list ]; then
    case $out in /*) ;; *) out=$PWD/$out ;; esac   # the app starts in /, so pass an absolute path
    rm -f "$out"
fi
log=$(mktemp -t panelcam)
open -W -n "$app" --stdout "$log" --stderr "$log" --args "$out" "$@"
cat "$log"
rm -f "$log"
[ "$out" = list ] || [ -f "$out" ]
