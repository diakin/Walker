#!/bin/sh
# Map wk_site "Construction Site", final (WALKER, 01.12.2026).
#
#   walker/tools/build_site.sh <q3map binary> <bspc binary>
#
# Result: walker/dist/basewalker/wk_site.pk3 - the map (bsp, aas, casters, textures, sky, shader,
# arena, levelshot = the plan from above). The draft (wireframe look) is built by build_site_draft.sh.
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
TOOLS="$ROOT/walker/tools"
Q3MAP=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
BSPC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
STAGE=${WALKER_STAGE:-/tmp/walker_site}

rm -rf "$STAGE"
# q3map finds the game directory by a "quake*" component in the path
mkdir -p "$STAGE/map" "$STAGE/quake3/basewalker"
# statues first (02.12.2026): the map takes their collision and the crane slings from statue_layout.json
python3 "$TOOLS/make_site_statue.py" "$STAGE/map"
python3 "$TOOLS/make_map_site.py" "$STAGE/map" "$STAGE/quake3/basewalker" | grep -v "^props:"
# construction machines (01.12.2026): detailed models drawn by the game (misc_walker_model),
# baked like the weapons: wear x6 wider, lighter chips, dirt from below; 1024 atlas since
# 01.12.2026 (the game draws them 6-7 times smaller, q3_scale in make_site_machines.py)
python3 "$TOOLS/make_site_machines.py" "$STAGE/map"
WALKER_BAKE_DIR=models/sitemachines WALKER_BAKE_SHADER=scripts/walker_site_machines.shader WALKER_BAKE_SCALE=6 \
WALKER_BAKE_RESOLUTION=1024 WALKER_BAKE_SUPERSAMPLE=1 WALKER_BAKE_WEAR=0.3 \
	python3 "$TOOLS/bake_weapons.py" "$STAGE/map" | grep "^bake_weapons"
# bronze statues (02.12.2026): four small ones on the pedestal and the giant in parts, baked the
# same way, no wear, 2048; the models are made before the map (statue_layout.json - collision);
# receiveNoShadows (02.12.2026): the stencil shadows do not darken the bronze (tr_sunshadow.c)
WALKER_BAKE_DIR=models/sitestatue WALKER_BAKE_SHADER=scripts/walker_site_statue.shader WALKER_BAKE_SCALE=6 \
WALKER_BAKE_RESOLUTION=2048 WALKER_BAKE_SUPERSAMPLE=1 WALKER_BAKE_WEAR=0 WALKER_BAKE_KEYWORDS=receiveNoShadows \
	python3 "$TOOLS/bake_weapons.py" "$STAGE/map" | grep "^bake_weapons"
# ready DDS (02.12.2026): the colour atlases DXT1, the relief of the machines BC5 - no JPG
# decoding and no mipmaps on the processor while the map loads (renderer/tr_image.c)
python3 "$TOOLS/make_dds.py" --folders "$STAGE/map/models/sitestatue" "$STAGE/map/models/sitemachines"
cd "$STAGE/quake3/basewalker/maps"
"$Q3MAP" wk_site.map > "$STAGE/q3map_bsp.log" 2>&1
"$Q3MAP" -vis wk_site.map > "$STAGE/q3map_vis.log" 2>&1
# sun + weak light from the sky dome (48 directions, WALKER patch in q3map/light.c); 15, not 24
# as on the other maps (01.12.2026): darker shadows, see make_map_site.py
"$Q3MAP" -light -skylight 15 48 wk_site.map > "$STAGE/q3map_light.log" 2>&1
"$BSPC" -cfg "$ROOT/walker/maps/aas_walker.cfg" -bsp2aas wk_site.bsp > "$STAGE/bspc.log" 2>&1
grep "total reachability\|numareas =" "$STAGE/bspc.log" || true
mkdir -p "$STAGE/map/maps"
cp wk_site.bsp wk_site.aas "$STAGE/map/maps/"
rm -f "$ROOT/walker/dist/basewalker/wk_site.pk3"
cd "$STAGE/map" && zip -q -r -9 "$ROOT/walker/dist/basewalker/wk_site.pk3" .
ls -la "$ROOT/walker/dist/basewalker/wk_site.pk3"
