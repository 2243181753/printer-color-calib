set -e
a="../../outputs/佳能校色打印机管理.app/Contents"
mkdir -p "$a/MacOS" "$a/Resources"
cp helper.py "$a/Resources/"
swiftc -O chart.swift -o "$a/MacOS/chartbin"
cp calib.py "$a/Resources/"
cp "$a/MacOS/chartbin" "$a/Resources/chartbin"
cp AppIcon.icns "$a/Resources/"
cat > "$a/Info.plist" <<'PL'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIconFile</key><string>AppIcon</string>
<key>CFBundleIdentifier</key><string>local.tr4650.ColorQueueManager</string>
<key>CFBundleExecutable</key><string>ColorPanel</string>
<key>CFBundleName</key><string>佳能校色打印机管理</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>2.2</string>
<key>CFBundleVersion</key><string>22</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PL
swiftc -parse-as-library -swift-version 5 -target arm64-apple-macosx14.0 Panel.swift -o "$a/MacOS/ColorPanel"
codesign --force --sign - "${a%/Contents}"
