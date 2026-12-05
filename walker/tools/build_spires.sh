#!/bin/sh
# Map wk_spires "Golden Spires" (WALKER, 05.12.2026): beacons, golden city, purple fog at the edge.
#
#   walker/tools/build_spires.sh <q3map binary> <bspc binary>
#
# Result: walker/dist/basewalker/wk_spires.pk3 - the map (bsp, aas, casters, textures, sky, shader,
# arena, levelshot). The bot navigation is built from a copy of the map (WALKER_NAV=1) with the
# invisible wall at the edge of the fog, so the bots do not route through the fog; the AAS gets
# the checksum of the real map (BSPC_CHECKSUM_FROM).
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
TOOLS="$ROOT/walker/tools"
Q3MAP=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
BSPC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
STAGE=${WALKER_STAGE:-/tmp/walker_spires}

rm -rf "$STAGE"
# q3map finds the game directory by a "quake*" component in the path
mkdir -p "$STAGE/map" "$STAGE/quake3/basewalker"
python3 "$TOOLS/spires_balance.py" "$STAGE/balance.png" "$STAGE/balance.md" | tail -1
python3 "$TOOLS/make_map_spires.py" "$STAGE/map" "$STAGE/quake3/basewalker" | grep -v "^props:"
cd "$STAGE/quake3/basewalker/maps"
"$Q3MAP" wk_spires.map > "$STAGE/q3map_bsp.log" 2>&1
"$Q3MAP" -vis wk_spires.map > "$STAGE/q3map_vis.log" 2>&1
# purple sun, purple sky light (-skycolor, WALKER patch in q3map/light.c) and the lamps
"$Q3MAP" -light -skylight 24 48 -skycolor 0.80 0.56 1.06 wk_spires.map > "$STAGE/q3map_light.log" 2>&1
rm -rf "$STAGE/nav" && mkdir -p "$STAGE/nav/data" "$STAGE/nav/quake3/basewalker"
WALKER_NAV=1 python3 "$TOOLS/make_map_spires.py" "$STAGE/nav/data" "$STAGE/nav/quake3/basewalker" > "$STAGE/nav.log"
(cd "$STAGE/nav/quake3/basewalker/maps" && "$Q3MAP" wk_spires.map > "$STAGE/q3map_nav.log" 2>&1)
BSPC_CHECKSUM_FROM="$STAGE/quake3/basewalker/maps/wk_spires.bsp" \
	"$BSPC" -cfg "$ROOT/walker/maps/aas_walker.cfg" -bsp2aas "$STAGE/nav/quake3/basewalker/maps/wk_spires.bsp" > "$STAGE/bspc.log" 2>&1
grep "total reachability\|numareas =" "$STAGE/bspc.log" || true
mkdir -p "$STAGE/map/maps"
cp wk_spires.bsp "$STAGE/map/maps/"
cp "$STAGE/nav/quake3/basewalker/maps/wk_spires.aas" "$STAGE/map/maps/"
rm -f "$ROOT/walker/dist/basewalker/wk_spires.pk3"
cd "$STAGE/map" && zip -q -r -9 "$ROOT/walker/dist/basewalker/wk_spires.pk3" .
ls -la "$ROOT/walker/dist/basewalker/wk_spires.pk3"
