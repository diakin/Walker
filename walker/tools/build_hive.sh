#!/bin/sh
# Map wk_hive "Hive" (WALKER, 05.12.2026): beacons, an alien world in the spirit of the StarCraft zerg, creep slows robots.
#
#   walker/tools/build_hive.sh <q3map binary> <bspc binary>
#
# Result: walker/dist/basewalker/wk_hive.pk3 - the map (bsp, aas, casters, textures, sky, shader,
# arena, levelshot). The bot navigation is built from a copy of the map (WALKER_NAV=1) with the small
# bumps of the relief cut (fewer AAS areas); the AAS gets
# the checksum of the real map (BSPC_CHECKSUM_FROM).
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
TOOLS="$ROOT/walker/tools"
Q3MAP=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
BSPC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
STAGE=${WALKER_STAGE:-/tmp/walker_hive}

rm -rf "$STAGE"
# q3map finds the game directory by a "quake*" component in the path
mkdir -p "$STAGE/map" "$STAGE/quake3/basewalker"
python3 "$TOOLS/hive_balance.py" "$STAGE/balance.png" "$STAGE/balance.md" | tail -1
python3 "$TOOLS/make_map_hive.py" "$STAGE/map" "$STAGE/quake3/basewalker" | grep -v "^props:"
cd "$STAGE/quake3/basewalker/maps"
"$Q3MAP" wk_hive.map > "$STAGE/q3map_bsp.log" 2>&1
"$Q3MAP" -vis wk_hive.map > "$STAGE/q3map_vis.log" 2>&1
# low orange sun, hazy sky light (-skycolor, WALKER patch in q3map/light.c) and the glow lights
"$Q3MAP" -light -skylight 14 32 -skycolor 0.80 0.62 0.70 wk_hive.map > "$STAGE/q3map_light.log" 2>&1
rm -rf "$STAGE/nav" && mkdir -p "$STAGE/nav/data" "$STAGE/nav/quake3/basewalker"
WALKER_NAV=1 python3 "$TOOLS/make_map_hive.py" "$STAGE/nav/data" "$STAGE/nav/quake3/basewalker" > "$STAGE/nav.log"
(cd "$STAGE/nav/quake3/basewalker/maps" && "$Q3MAP" wk_hive.map > "$STAGE/q3map_nav.log" 2>&1)
BSPC_CHECKSUM_FROM="$STAGE/quake3/basewalker/maps/wk_hive.bsp" \
	"$BSPC" -cfg "$ROOT/walker/maps/aas_walker.cfg" -bsp2aas "$STAGE/nav/quake3/basewalker/maps/wk_hive.bsp" > "$STAGE/bspc.log" 2>&1
grep "total reachability\|numareas =" "$STAGE/bspc.log" || true
mkdir -p "$STAGE/map/maps"
cp wk_hive.bsp "$STAGE/map/maps/"
cp "$STAGE/nav/quake3/basewalker/maps/wk_hive.aas" "$STAGE/map/maps/"
rm -f "$ROOT/walker/dist/basewalker/wk_hive.pk3"
cd "$STAGE/map" && zip -q -r -9 "$ROOT/walker/dist/basewalker/wk_hive.pk3" .
ls -la "$ROOT/walker/dist/basewalker/wk_hive.pk3"
