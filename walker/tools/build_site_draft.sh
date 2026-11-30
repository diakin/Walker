#!/bin/sh
# Map wk_site "Construction Site", draft (WALKER, 30.11.2026).
#
#   walker/tools/build_site_draft.sh <q3map binary> <bspc binary>
#
# Result: walker/dist/basewalker/wk_site.pk3 - the map (bsp, aas, textures, shader, arena,
# levelshot = the plan from above).
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
TOOLS="$ROOT/walker/tools"
Q3MAP=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
BSPC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
STAGE=${WALKER_STAGE:-/tmp/walker_site}

rm -rf "$STAGE"
# q3map finds the game directory by a "quake*" component in the path
mkdir -p "$STAGE/quake3/basewalker" "$STAGE/pk3/maps" "$STAGE/pk3/scripts" "$STAGE/pk3/textures" "$STAGE/pk3/levelshots"

python3 "$TOOLS/make_map_site_draft.py" "$STAGE/quake3/basewalker"
cd "$STAGE/quake3/basewalker/maps"
"$Q3MAP" wk_site.map
"$Q3MAP" -vis wk_site.map
"$Q3MAP" -light -skylight 24 48 wk_site.map
"$BSPC" -cfg "$ROOT/walker/maps/aas_walker.cfg" -bsp2aas wk_site.bsp

cp wk_site.bsp wk_site.aas "$STAGE/pk3/maps/"
cp -r ../textures/sitedraft "$STAGE/pk3/textures/"
cp ../scripts/sitedraft.shader ../scripts/wk_site.arena "$STAGE/pk3/scripts/"
cp ../levelshots/wk_site.jpg "$STAGE/pk3/levelshots/"
rm -f "$ROOT/walker/dist/basewalker/wk_site.pk3"
cd "$STAGE/pk3" && zip -q -r -9 "$ROOT/walker/dist/basewalker/wk_site.pk3" .
ls -la "$ROOT/walker/dist/basewalker/wk_site.pk3"
