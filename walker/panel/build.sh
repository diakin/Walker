#!/bin/sh
# WALKER: builds walker-panel.exe (the control panel of the servers, Win64) with Free Pascal
# and the sources of the LCL of Lazarus - without lazbuild: the packages of FPC and of Lazarus
# are compiled from their sources (the units of the packages for Win64 are not installed).
#
#   walker/panel/build.sh
#
# Needs (Debian/Ubuntu): fpc-3.2.2, fpc-source-3.2.2, fp-units-win-rtl-3.2.2, lazarus-src-3.0,
# mingw-w64 (windres for the icon and the manifest).
# Result: walker/dist/server/walker-panel.exe
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
FPCSRC=${FPCSRC:-/usr/share/fpcsrc/3.2.2}
LAZ=${LAZARUS:-/usr/lib/lazarus/3.0}
WORK=${WORK:-/tmp/walker_panel_build}
OUT="$ROOT/walker/dist/server"
mkdir -p "$WORK/units" "$OUT"

# the packages of FPC the LCL needs: their source folders (the Windows ones first)
CFG="$WORK/paths.cfg"
: > "$WORK/dirs.txt"
for package in fcl-base fcl-extra fcl-image fcl-json fcl-net fcl-process fcl-registry fcl-res fcl-web fcl-xml fcl-passrc hash openssl pasjpeg paszlib regexpr winunits-base winunits-jedi chm; do
  find "$FPCSRC/packages/$package" -type d -path "*/src*" | grep -v -E "/(unix|linux|bsd|darwin|amiga|aros|morphos|os2|emx|go32v2|msdos|netware|netwlibc|wince|beos|haiku|android|macos|nativent|wasi|embedded|palmos|symbian|atari|freebsd|openbsd|netbsd|solaris|aix|dragonfly|qnx|jvm|java|osx|ios)(/|$)" | grep -v -E "/(examples|tests|test)(/|$)" >> "$WORK/dirs.txt"
done
{ grep -E "/win(64)?$|/windows$" "$WORK/dirs.txt"; grep -v -E "/win(64)?$|/windows$" "$WORK/dirs.txt"; } > "$WORK/dirs2.txt"
{ sed 's|^|-Fu|' "$WORK/dirs2.txt"; sed 's|^|-Fi|' "$WORK/dirs2.txt"; } > "$CFG"
cat >> "$CFG" <<EOF2
-dLCL
-dLCLwin32
-Fu$LAZ/lcl/interfaces/win32
-Fi$LAZ/lcl/interfaces/win32
-Fu$LAZ/lcl
-Fi$LAZ/lcl/include
-Fu$LAZ/lcl/widgetset
-Fu$LAZ/lcl/forms
-Fu$LAZ/components/lazutils
-Fi$LAZ/components/lazutils
-Fu$LAZ/components/freetype
-Fu$LAZ/components/turbopower_ipro
-Fi$LAZ/components/turbopower_ipro
-Fu$LAZ/components/lazcontrols
EOF2

# the icon and the manifest (a .res file is the same for 32 and 64 bits)
cd "$HERE"
i686-w64-mingw32-windres -O res -o "$WORK/walkerpanel.res" walkerpanel.rc
cp "$WORK/walkerpanel.res" "$HERE/walkerpanel.res"

ppcx64 -Twin64 -Px86_64 -MObjFPC -Scghi -O2 -WG -vew @"$CFG" -FU"$WORK/units" -o"$OUT/walker-panel.exe" walkerpanel.lpr
rm -f "$HERE/walkerpanel.res"
ls -la "$OUT/walker-panel.exe"
