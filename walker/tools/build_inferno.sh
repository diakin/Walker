#!/bin/sh
# Map wk_inferno "Inferno" (WALKER, 05.12.2026): beacon capture, lava chasm on the east side.
#
#   walker/tools/build_inferno.sh <q3map binary> <bspc binary>
#
# Result: walker/dist/basewalker/wk_inferno.pk3 - the map (bsp, aas, casters, textures, sky, shader,
# arena, levelshot, lava sound). Layout and balance check: inferno_layout.py, inferno_balance.py.
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
TOOLS="$ROOT/walker/tools"
Q3MAP=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
BSPC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
STAGE=${WALKER_STAGE:-/tmp/walker_inferno}

rm -rf "$STAGE"
# q3map finds the game directory by a "quake*" component in the path
mkdir -p "$STAGE/map" "$STAGE/quake3/basewalker"
python3 "$TOOLS/inferno_balance.py"
python3 "$TOOLS/make_map_inferno.py" "$STAGE/map" "$STAGE/quake3/basewalker"
cd "$STAGE/quake3/basewalker/maps"
"$Q3MAP" wk_inferno.map > "$STAGE/q3map_bsp.log" 2>&1
"$Q3MAP" -vis wk_inferno.map > "$STAGE/q3map_vis.log" 2>&1
# sun + weak light from the sky dome (48 directions, WALKER patch in q3map/light.c); the lava
# lights the chasm walls itself (q3map_surfacelight), braziers - point lights
"$Q3MAP" -light -skylight 12 48 wk_inferno.map > "$STAGE/q3map_light.log" 2>&1
# bot navigation (AAS) from a simplified copy of the map (WALKER_NAV=1: flat field, no small
# details, simple chasm edge): the real map gave 23 500 areas and overflowed the reachability
# limit of bspc; the AAS gets the checksum of the real map (BSPC_CHECKSUM_FROM)
rm -rf "$STAGE/nav" && mkdir -p "$STAGE/nav/data" "$STAGE/nav/quake3/basewalker"
WALKER_NAV=1 python3 "$TOOLS/make_map_inferno.py" "$STAGE/nav/data" "$STAGE/nav/quake3/basewalker" > /dev/null
(cd "$STAGE/nav/quake3/basewalker/maps" && "$Q3MAP" wk_inferno.map > "$STAGE/nav_bsp.log" 2>&1)
(cd "$STAGE/nav/quake3/basewalker/maps" && BSPC_CHECKSUM_FROM="$STAGE/quake3/basewalker/maps/wk_inferno.bsp" \
	"$BSPC" -cfg "$ROOT/walker/maps/aas_walker.cfg" -bsp2aas wk_inferno.bsp > "$STAGE/bspc.log" 2>&1)
grep -a "total reachability" "$STAGE/nav/quake3/basewalker/maps/bspc.log" || true
mkdir -p "$STAGE/map/maps"
cp wk_inferno.bsp "$STAGE/map/maps/"
cp "$STAGE/nav/quake3/basewalker/maps/wk_inferno.aas" "$STAGE/map/maps/"
rm -f "$ROOT/walker/dist/basewalker/wk_inferno.pk3"
cd "$STAGE/map" && zip -q -r -9 "$ROOT/walker/dist/basewalker/wk_inferno.pk3" .
ls -la "$ROOT/walker/dist/basewalker/wk_inferno.pk3"
