#!/bin/sh
# Проверка тембра и ограничителя звука (WALKER, 30.11.2026): sound_tone_test.c против кода
# микшера сейчас и до исправления. usage: sound_tone_test.sh <шаги.wav>
set -e
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
work=$(mktemp -d)
sed -n '/TONE-CORE-BEGIN/,/TONE-CORE-END/p' "$root/code/client/snd_mix.c" > "$work/core_new.c"
git -C "$root" show 4b6fcee:code/client/snd_mix.c | sed -n '/^#define TONE_BASS_HZ/,/^void S_PaintChannels/p' | sed '$d' > "$work/core_old.c"
cp "$here/sound_tone_test.c" "$work/"
cc -O2 -w -I"$work" -o "$work/test_new" "$work/sound_tone_test.c" -lm
cc -O2 -w -I"$work" -DOLD -o "$work/test_old" "$work/sound_tone_test.c" -lm
for build in old new; do
	echo "== $build"
	for bass in -12 -6 0 6 12; do "$work/test_$build" "$1" $bass 0 0.8 190; done
	for treble in -12 12; do "$work/test_$build" "$1" 0 $treble 0.8 190; done
	"$work/test_$build" "$1" 12 12 1.0 255
	"$work/test_$build" "$1" 0 0 1.0 255 800
done
rm -rf "$work"
