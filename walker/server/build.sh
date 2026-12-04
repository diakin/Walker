#!/bin/sh
# WALKER account server build: Go 1.20 (the last Go whose programs run on Windows 7).
# Output: walker/dist/server/walker-server.exe (Windows 7/10/11, 64 bit),
# walker-server-linux (a rented Linux server) and WalkerServerSetup-<version>.exe
# (the installer, NSIS: apt install nsis). Go 1.20: GO120 or /opt/go120src/go
# (built from the go1.20.14 sources, see DEVELOPMENT.md, section 18).
set -e
cd "$(dirname "$0")"
GO120=${GO120:-/opt/go120src/go}
export PATH="$GO120/bin:$PATH" GOTOOLCHAIN=local CGO_ENABLED=0
go version | grep -q "go1.20" || { echo "need Go 1.20 in $GO120"; exit 1; }
OUT=../dist/server
mkdir -p "$OUT"
# the catalog of robots and weapons from the tables of the game (catalog.go embeds it);
# without gcc the catalog.json of the repository stays
GAME=../../code/game
if command -v gcc >/dev/null; then
	gcc -O1 -w -I"$GAME" -o /tmp/walker_export_catalog catalog/export_catalog.c "$GAME/bg_robots.c" "$GAME/q_shared.c" "$GAME/q_math.c" -lm
	/tmp/walker_export_catalog > catalog.json
else
	echo "gcc not found: catalog.json is not printed again"
fi
go vet ./...
go test ./...
GOOS=windows GOARCH=amd64 go build -trimpath -ldflags "-s -w" -o "$OUT/walker-server.exe" .
GOOS=linux GOARCH=amd64 go build -trimpath -ldflags "-s -w" -o "$OUT/walker-server-linux" .
# the control panel (04.12.2026, walker/panel, Lazarus): walker-panel.exe; without Free
# Pascal the one already built is taken
if command -v ppcx64 >/dev/null && [ -d /usr/lib/lazarus/3.0/lcl ]; then
	../panel/build.sh
fi
if [ ! -f "$OUT/walker-panel.exe" ]; then
	echo "walker-panel.exe not built: walker/panel/build.sh needs fpc and the sources of Lazarus"
	exit 1
fi
# the installer (NSIS 3, stage 3): WalkerServerSetup-<version>.exe
VERSION=$(sed -n 's/^const serverVersion = "\([0-9.]*\).*/\1/p' main.go)
if command -v makensis >/dev/null; then
	rm -f "$OUT"/WalkerServerSetup-*.exe
	(cd installer && makensis -V2 -DVERSION="$VERSION" -DSOURCE="$(cd ../$OUT && pwd)" -DOUTFILE="$(cd ../$OUT && pwd)/WalkerServerSetup-$VERSION.exe" walker-server.nsi)
else
	echo "makensis (NSIS 3) not found: no installer"
fi
ls -la "$OUT"
