#!/bin/sh
# Packs the WALKER base data into several pk3 files (30.11.2026).
#
#   walker/tools/pack_paks.sh <data folder> <basewalker folder>
#
# One pak0.pk3 grew past 50 MB, the size GitHub warns about (the hard limit is 100 MB).
# The engine loads every pk3 of the game folder, so the data is split by folders, each
# file goes into exactly one pak (no file overrides another):
#   pak0.pk3 - everything except the robot models: scripts, menus, sounds, QVMs, weapons
#   pak1.pk3 - models/players/walker (K7)
#   pak2.pk3, pak3.pk3, ... - one pak for every other robot, folders in alphabetical order
# Since 01.12.2026 the atlases are ready DDS files (make_dds.py): colour in DXT1 packs
# 2.5 times larger than JPG, two robots in one pak came to 45 MB.
set -e
DATA=$(cd "$1" && pwd)
DIST=$(cd "$2" && pwd)
LIST=$(mktemp)

rm -f "$DIST"/pak[0-9]*.pk3
cd "$DATA"
# pak0: all files outside models/players
find . -type f ! -path './models/players/*' | sed 's|^\./||' | sort > "$LIST"
zip -q -9 "$DIST/pak0.pk3" -@ < "$LIST"
# pak1: K7
zip -q -r -9 "$DIST/pak1.pk3" models/players/walker
# pak2...: the other robots, one each
NUMBER=2
for ROBOT in $(find models/players -mindepth 1 -maxdepth 1 -type d ! -name walker | sort); do
  zip -q -r -9 "$DIST/pak$NUMBER.pk3" "$ROBOT"
  NUMBER=$((NUMBER + 1))
done
rm -f "$LIST"
ls -la "$DIST"/pak*.pk3
