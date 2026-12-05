#!/bin/sh
# Map wk_orbital "Orbital Yard" (WALKER, 05.12.2026): beacons, a space station in the spirit of
# the StarCraft terrans, two deck levels, the planet below.
#
#   walker/tools/build_orbital.sh <q3map binary> <bspc binary>
#
# Result: walker/dist/basewalker/wk_orbital.pk3 - the map (bsp, aas, textures, sky, shader, arena,
# levelshot). The bot navigation is built from the map itself: the edge of the station is an
# invisible wall (common/clip).
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
TOOLS="$ROOT/walker/tools"
Q3MAP=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
BSPC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
STAGE=${WALKER_STAGE:-/tmp/walker_orbital}

rm -rf "$STAGE"
# q3map finds the game directory by a "quake*" component in the path
mkdir -p "$STAGE/map" "$STAGE/quake3/basewalker"
python3 "$TOOLS/orbital_balance.py" "$STAGE/balance.png" "$STAGE/balance.md" | tail -2
python3 "$TOOLS/make_map_orbital.py" "$STAGE/map" "$STAGE/quake3/basewalker" | grep -v "^props:"
cd "$STAGE/quake3/basewalker/maps"
"$Q3MAP" wk_orbital.map > "$STAGE/q3map_bsp.log" 2>&1
"$Q3MAP" -vis wk_orbital.map > "$STAGE/q3map_vis.log" 2>&1
# white sun, cold faint sky light (-skycolor, WALKER patch in q3map/light.c), lamps and windows
"$Q3MAP" -light -skylight 10 32 -skycolor 0.55 0.66 1.0 wk_orbital.map > "$STAGE/q3map_light.log" 2>&1
"$BSPC" -cfg "$ROOT/walker/maps/aas_walker.cfg" -bsp2aas "$STAGE/quake3/basewalker/maps/wk_orbital.bsp" > "$STAGE/bspc.log" 2>&1
grep "total reachability\|numareas =" "$STAGE/bspc.log" || true
mkdir -p "$STAGE/map/maps"
cp wk_orbital.bsp wk_orbital.aas "$STAGE/map/maps/"
rm -f "$ROOT/walker/dist/basewalker/wk_orbital.pk3"
cd "$STAGE/map" && zip -q -r -9 "$ROOT/walker/dist/basewalker/wk_orbital.pk3" .
ls -la "$ROOT/walker/dist/basewalker/wk_orbital.pk3"
