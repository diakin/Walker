#!/bin/sh
# WALKER account server build: Go 1.20 (the last Go whose programs run on Windows 7).
# Output: walker/dist/server/walker-server.exe (Windows 7/10/11, 64 bit) and
# walker-server-linux (a rented Linux server). Go 1.20: GO120 or /opt/go120src/go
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
ls -la "$OUT"
