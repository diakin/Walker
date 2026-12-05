"""Карты грунта под рельефом для звука шагов (05.12.2026).

python3 walker/tools/make_step_masks.py <basewalker> <папка вывода>

Рельеф каждой карты - один шейдер (textures/walker/terrain*), а трава, земля и камень на нём
нарисованы цветовой картой (clampmap в шейдере). Скрипт берёт эту цветовую карту и её
проекцию (tcGen vector, tcMod transform) из шейдера в pk3 карты и пишет maps/<карта>.steps:
по клетке 256x256 - вид грунта. cgame (CG_GroundStep) читает файл при загрузке карты и
смотрит в него, когда нога стоит на поверхности с видом "terrain" (scripts/walker_steps.txt).

Формат (little-endian): "WSTP", int ширина, int высота, float a, b, c, d
(s = x * a + c, t = y * b + d, клетка = s * ширина, t * высота), затем байты клеток:
0 - нет, 1 - трава, 2 - земля, 3 - камень.
"""
import glob, io, os, re, struct, sys, zipfile
import numpy as np
from PIL import Image
from scipy import ndimage

BASE = sys.argv[1]
OUT = sys.argv[2]
SIZE = 256
KIND_GRASS, KIND_DIRT, KIND_STONE = 1, 2, 3


def bsp_shaders(data):
    offset, length = struct.unpack_from('<ii', data, 8 + 1 * 8)
    return [data[offset + index * 72:offset + index * 72 + 64].split(b'\0')[0].decode()
            for index in range(length // 72)]


def colormap_stage(shader_text, shader):
    """(картинка, a, b, c, d) стадии clampmap шейдера shader."""
    match = re.search(r'^' + re.escape(shader) + r'\s*\n\{(.*?)\n\}', shader_text, re.S | re.M)
    if not match:
        return None
    for stage in re.findall(r'\{([^{}]*)\}', match.group(1)):
        image = re.search(r'clampmap\s+(\S+)', stage)
        vector = re.search(r'tcGen\s+vector\s*\(\s*(\S+)\s+\S+\s+\S+\s*\)\s*\(\s*\S+\s+(\S+)\s+\S+\s*\)', stage)
        if not image or not vector:
            continue
        transform = re.search(r'tcMod\s+transform\s+\S+\s+\S+\s+\S+\s+\S+\s+(\S+)\s+(\S+)', stage)
        shift_s, shift_t = (float(transform.group(1)), float(transform.group(2))) if transform else (0.0, 0.0)
        return image.group(1), float(vector.group(1)), float(vector.group(2)), shift_s, shift_t
    return None


def classify(rgb):
    """вид грунта по цвету: зелёное - трава, серое - камень (скала, бетон, щебень), прочее - земля."""
    red, green, blue = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    spread = rgb.max(axis=2) - rgb.min(axis=2)
    kinds = np.full(red.shape, KIND_DIRT, np.uint8)
    kinds[(spread < 20) & (rgb.mean(axis=2) > 70)] = KIND_STONE
    kinds[(green > red * 1.06) & (green > blue * 1.12)] = KIND_GRASS
    # без крапа: вид клетки - преобладающий в окрестности 5x5
    shares = [ndimage.uniform_filter((kinds == kind).astype(float), 5, mode='nearest')
              for kind in (KIND_GRASS, KIND_DIRT, KIND_STONE)]
    return (np.argmax(shares, axis=0) + 1).astype(np.uint8)


def main():
    os.makedirs(os.path.join(OUT, 'maps'), exist_ok=True)
    for pk3 in sorted(glob.glob(os.path.join(BASE, 'wk_*.pk3'))):
        archive = zipfile.ZipFile(pk3)
        names = archive.namelist()
        shader_text = ''.join(archive.read(name).decode('latin-1') for name in names
                              if name.startswith('scripts/') and name.endswith('.shader'))
        for bsp in [name for name in names if name.endswith('.bsp')]:
            map_name = os.path.splitext(os.path.basename(bsp))[0]
            terrains = [name for name in bsp_shaders(archive.read(bsp)) if name.startswith('textures/walker/terrain')]
            for terrain in terrains:
                stage = colormap_stage(shader_text, terrain)
                if not stage:
                    continue
                image_name, scale_s, scale_t, shift_s, shift_t = stage
                found = [name for name in names if os.path.splitext(name)[0] == os.path.splitext(image_name)[0]]
                if not found:
                    print(map_name, terrain, 'no image', image_name)
                    continue
                image = Image.open(io.BytesIO(archive.read(found[0]))).convert('RGB')
                rgb = np.asarray(image.resize((SIZE, SIZE), Image.BOX)).astype(float)
                kinds = classify(rgb)
                with open(os.path.join(OUT, 'maps', map_name + '.steps'), 'wb') as file:
                    file.write(b'WSTP' + struct.pack('<ii4f', SIZE, SIZE, scale_s, scale_t, shift_s, shift_t))
                    file.write(kinds.tobytes())
                counts = np.bincount(kinds.ravel(), minlength=4)
                print(f'{map_name}: {terrain} grass {counts[1] / kinds.size:.0%} dirt {counts[2] / kinds.size:.0%} '
                      f'stone {counts[3] / kinds.size:.0%}')
                preview = np.array([[0, 0, 0], [60, 170, 60], [150, 100, 50], [170, 170, 170]], np.uint8)[kinds]
                Image.fromarray(preview).save(os.path.join(OUT, map_name + '_steps.png'))
                break


main()
