#!/bin/sh
# Map wk_harbor "Harbor" (WALKER, 05.12.2026): beacon capture in the style of Ultima Online - a log
# village (blue, north), a stone port town (red, south), the sea on the east, grey cliffs around,
# moongates and caves as teleports.
#
#   walker/tools/build_harbor.sh <q3map binary> <bspc binary>
#
# Result: walker/dist/basewalker/wk_harbor.pk3 - the map (bsp, aas, casters, textures, models, sky,
# shader, arena, levelshot, sounds of the sea and the gates). Layout and balance check:
# harbor_layout.py, harbor_balance.py.
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
TOOLS="$ROOT/walker/tools"
Q3MAP=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
BSPC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
STAGE=${WALKER_STAGE:-/tmp/walker_harbor}

rm -rf "$STAGE"
# q3map finds the game directory by a "quake*" component in the path
mkdir -p "$STAGE/map" "$STAGE/quake3/basewalker"
python3 "$TOOLS/harbor_balance.py"
python3 "$TOOLS/make_map_harbor.py" "$STAGE/map" "$STAGE/quake3/basewalker"
cd "$STAGE/quake3/basewalker/maps"
"$Q3MAP" wk_harbor.map > "$STAGE/q3map_bsp.log" 2>&1
"$Q3MAP" -vis wk_harbor.map > "$STAGE/q3map_vis.log" 2>&1
# sun + light from the sky dome (48 directions, WALKER patch in q3map/light.c); the gates - point lights
"$Q3MAP" -light -skylight 16 48 wk_harbor.map > "$STAGE/q3map_light.log" 2>&1
# bot navigation (AAS) from a simplified copy of the map (WALKER_NAV=1: flat field, buildings as
# blocks, no roofs, trees as trunks, a wall along the shore - bots do not go into the sea); the
# AAS gets the checksum of the real map (BSPC_CHECKSUM_FROM). The teleporters are the same.
rm -rf "$STAGE/nav" && mkdir -p "$STAGE/nav/data" "$STAGE/nav/quake3/basewalker"
WALKER_NAV=1 python3 "$TOOLS/make_map_harbor.py" "$STAGE/nav/data" "$STAGE/nav/quake3/basewalker" > /dev/null
(cd "$STAGE/nav/quake3/basewalker/maps" && "$Q3MAP" wk_harbor.map > "$STAGE/nav_bsp.log" 2>&1)
(cd "$STAGE/nav/quake3/basewalker/maps" && BSPC_CHECKSUM_FROM="$STAGE/quake3/basewalker/maps/wk_harbor.bsp" \
	"$BSPC" -cfg "$ROOT/walker/maps/aas_walker.cfg" -bsp2aas wk_harbor.bsp > "$STAGE/bspc.log" 2>&1)
grep -a "total reachability\|teleport" "$STAGE/nav/quake3/basewalker/maps/bspc.log" || true
mkdir -p "$STAGE/map/maps"
cp wk_harbor.bsp "$STAGE/map/maps/"
cp "$STAGE/nav/quake3/basewalker/maps/wk_harbor.aas" "$STAGE/map/maps/"
# the models are part of the bsp (misc_model): the md3 files are not needed in the pk3
rm -f "$ROOT/walker/dist/basewalker/wk_harbor.pk3"
cd "$STAGE/map" && zip -q -r -9 "$ROOT/walker/dist/basewalker/wk_harbor.pk3" .
ls -la "$ROOT/walker/dist/basewalker/wk_harbor.pk3"
