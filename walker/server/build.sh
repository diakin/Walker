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
go vet ./...
GOOS=windows GOARCH=amd64 go build -trimpath -ldflags "-s -w" -o "$OUT/walker-server.exe" .
GOOS=linux GOARCH=amd64 go build -trimpath -ldflags "-s -w" -o "$OUT/walker-server-linux" .
# the installer (NSIS 3, stage 3): WalkerServerSetup-<version>.exe
VERSION=$(sed -n 's/^const serverVersion = "\([0-9.]*\).*/\1/p' main.go)
if command -v makensis >/dev/null; then
	rm -f "$OUT"/WalkerServerSetup-*.exe
	(cd installer && makensis -V2 -DVERSION="$VERSION" -DSOURCE="$(cd ../$OUT && pwd)" -DOUTFILE="$(cd ../$OUT && pwd)/WalkerServerSetup-$VERSION.exe" walker-server.nsi)
else
	echo "makensis (NSIS 3) not found: no installer"
fi
ls -la "$OUT"
