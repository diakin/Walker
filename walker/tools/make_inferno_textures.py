"""Текстуры карты «Inferno» в духе старых шутеров 90-х: свои, процедурные (ничего не взято из
Doom). Рисунок строится в 128 x 128 (или 64 x 128), цвета сводятся к короткой палитре, затем
увеличение x4 без сглаживания - крупные чёткие пиксели, как в играх того времени.

python3 make_inferno_textures.py <папка>   - сохранить все текстуры и лист предпросмотра

Функции возвращают PIL.Image (RGB) 512 x 512; генератор карты (make_map_inferno.py) берёт их
через textures().
"""
import math, os, sys
import numpy as np
from PIL import Image

LOW = 128           # рисунок
SCALE = 4           # увеличение без сглаживания


def rng(seed):
    return np.random.default_rng(seed)


def fft_noise(size, beta, seed, height=None):
    """шум со спектром 1/f^beta, бесшовный, нормирован в -1..1."""
    height = height or size
    random = rng(seed)
    fy = np.fft.fftfreq(height)[:, None]
    fx = np.fft.fftfreq(size)[None, :]
    radius = np.sqrt(fx * fx + fy * fy)
    radius[0, 0] = 1
    spectrum = (random.normal(size=(height, size)) + 1j * random.normal(size=(height, size))) / radius ** beta
    spectrum[0, 0] = 0
    field = np.real(np.fft.ifft2(spectrum))
    return field / (np.abs(field).max() + 1e-9)


def worley(size, cells, seed, height=None, stretch=1.0):
    """расстояние до ближайшей и второй точки (бесшовно): (f1, f2, номер клетки)."""
    height = height or size
    random = rng(seed)
    points = random.random((cells, 2)) * [size, height]
    yy, xx = np.mgrid[0:height, 0:size] + 0.5
    best = np.full((height, size), 1e9)
    second = np.full((height, size), 1e9)
    index = np.zeros((height, size), int)
    for number, (px, py) in enumerate(points):
        for ox in (-size, 0, size):
            for oy in (-height, 0, height):
                distance = np.hypot((xx - px - ox) * stretch, yy - py - oy)
                closer = distance < best
                second = np.where(closer, best, np.minimum(second, distance))
                index = np.where(closer, number, index)
                best = np.minimum(best, distance)
    return best, second, index


def finish(color, colors=28, scale=SCALE):
    """палитра из colors цветов и крупные пиксели."""
    image = Image.fromarray(np.clip(color, 0, 255).astype(np.uint8))
    image = image.quantize(colors=colors, method=Image.MEDIANCUT, dither=Image.NONE).convert('RGB')
    return image.resize((image.width * scale, image.height * scale), Image.NEAREST)


def bevel(mask_edges, color, light=1.22, dark=0.62):
    """светлый край сверху-слева и тёмный снизу-справа у каждого блока (номер блока в mask_edges)."""
    up = np.roll(mask_edges, 1, 0) != mask_edges
    left = np.roll(mask_edges, 1, 1) != mask_edges
    down = np.roll(mask_edges, -1, 0) != mask_edges
    right = np.roll(mask_edges, -1, 1) != mask_edges
    factor = np.ones(mask_edges.shape)
    factor[up | left] = light
    factor[down | right] = dark
    return color * factor[..., None]


def blocks_layout(width, height, rows, min_len, max_len, seed, height_jitter=0):
    """номер блока в каждой точке и рисунок швов: ряды блоков случайной длины, со смещением."""
    random = rng(seed)
    ids = np.zeros((height, width), int)
    mortar = np.zeros((height, width), bool)
    number = 0
    y = 0
    row_heights = []
    while y < height:
        row_height = height // rows + (random.integers(-height_jitter, height_jitter + 1) if height_jitter else 0)
        row_height = max(4, min(row_height, height - y))
        if height - y - row_height < 4:
            row_height = height - y
        row_heights.append((y, row_height))
        y += row_height
    for y0, row_height in row_heights:
        x = int(random.integers(0, max_len))
        start = x
        while x < start + width:
            length = int(random.integers(min_len, max_len + 1))
            for column in range(x, min(x + length, start + width)):
                ids[y0:y0 + row_height, column % width] = number
            mortar[y0:y0 + row_height, x % width] = True
            number += 1
            x += length
        mortar[y0, :] = True
    return ids, mortar, number


def stone(seed=1, tone=(124, 122, 116)):
    """крупные серые каменные блоки с фаской, трещинами и пятнами."""
    random = rng(seed)
    ids, mortar, count = blocks_layout(LOW, LOW, 5, 22, 46, seed, height_jitter=4)
    shade = 0.82 + 0.3 * random.random(count)
    hue = random.normal(0, 4, (count, 3))
    noise = fft_noise(LOW, 1.2, seed + 1) * 0.12 + fft_noise(LOW, 0.6, seed + 2) * 0.08
    color = (np.array(tone) + hue[ids]) * shade[ids][..., None] * (1 + noise)[..., None]
    color = bevel(ids, color)
    color[mortar] = np.array(tone) * 0.32
    # трещины: случайные блуждания
    for _ in range(9):
        x, y = random.integers(0, LOW, 2)
        for _ in range(random.integers(6, 18)):
            color[y % LOW, x % LOW] *= 0.45
            x += random.integers(-1, 2)
            y += random.integers(0, 2)
    return finish(color, 24)


def stone_trim(seed=3):
    """светлый тёсаный камень для карнизов, колонн и обводов арок: полосы и простой орнамент."""
    random = rng(seed)
    yy, xx = np.mgrid[0:LOW, 0:LOW]
    base = np.array([150, 142, 128], float)
    noise = fft_noise(LOW, 1.1, seed) * 0.1
    color = base * (1 + noise)[..., None] * np.ones((LOW, LOW, 1))
    bands = [(0, 10), (54, 74), (118, 128)]
    for y0, y1 in bands:
        color[y0:y1] *= 0.86
        color[y0] *= 1.25
        color[y1 - 1] *= 0.6
    # между полосами - ряды прямоугольных выступов (зубчики)
    for row_top in (16, 80):
        for x0 in range(0, LOW, 16):
            color[row_top:row_top + 26, x0 + 2:x0 + 12] *= 1.08
            color[row_top, x0 + 2:x0 + 12] *= 1.25
            color[row_top + 25, x0 + 2:x0 + 12] *= 0.6
            color[row_top:row_top + 26, x0 + 11] *= 0.65
    color *= (0.95 + 0.1 * random.random((LOW, LOW)))[..., None]
    return finish(color, 20)


def brick_veins(seed=5):
    """тёмный кирпич с красными светящимися прожилками (трещины с раскалённым нутром)."""
    random = rng(seed)
    ids, mortar, count = blocks_layout(LOW, LOW, 12, 14, 22, seed)
    shade = 0.75 + 0.35 * random.random(count)
    base = np.array([74, 64, 60], float)
    noise = fft_noise(LOW, 1.0, seed + 1) * 0.15
    color = base * shade[ids][..., None] * (1 + noise)[..., None]
    color = bevel(ids, color, 1.3, 0.55)
    color[mortar] = [30, 24, 22]
    # прожилки: сверху вниз, ветвятся
    glow = np.zeros((LOW, LOW))
    for vein in range(3):
        x = float(vein * LOW / 3 + random.integers(0, LOW // 3))
        for y in range(LOW):
            x += random.normal(0, 0.9)
            column = int(x) % LOW
            glow[y, column] = 1.0
            glow[y, (column + 1) % LOW] = max(glow[y, (column + 1) % LOW], 0.55)
            if random.random() < 0.04:          # ответвление
                bx = column
                for by in range(y, min(LOW, y + random.integers(5, 14))):
                    bx += random.integers(-1, 2)
                    glow[by, bx % LOW] = max(glow[by, bx % LOW], 0.8)
    halo = np.clip(glow + 0.35 * (np.roll(glow, 1, 1) + np.roll(glow, -1, 1)), 0, 1)
    core = np.array([255, 120, 40])
    rim = np.array([170, 20, 12])
    color = color * (1 - halo[..., None]) + (rim * halo[..., None])
    color = np.where((glow > 0.9)[..., None], core, color)
    return finish(color, 28)


def metal_panels(seed=7, base=(104, 110, 116), stripe=False):
    """металлические панели базы: фаски, заклёпки, решётка вентиляции, лампочки; stripe -
    внизу полоса предупреждения (жёлто-чёрная)."""
    random = rng(seed)
    yy, xx = np.mgrid[0:LOW, 0:LOW]
    panel = (yy // 64) * 2 + (xx // 64)
    color = np.array(base, float) * (0.9 + 0.2 * random.random(4))[panel][..., None]
    color *= (1 + 0.08 * fft_noise(LOW, 1.3, seed))[..., None]
    color = bevel(panel, color, 1.35, 0.5)
    # заклёпки по углам панелей
    for py in (0, 64):
        for px in (0, 64):
            for dy, dx in ((5, 5), (5, 58), (58, 5), (58, 58)):
                color[py + dy, px + dx] = [190, 190, 186]
                color[py + dy + 1, px + dx + 1] = [40, 40, 42]
    # решётка вентиляции на одной панели, полоса с лампочками на другой
    for y in range(80, 112, 4):
        color[y:y + 2, 72:120] = [34, 36, 38]
        color[y + 2, 72:120] *= 1.3
    color[22:30, 12:52] = [44, 46, 48]
    for index, light in enumerate(([60, 230, 80], [230, 50, 40], [60, 230, 80])):
        color[24:28, 16 + index * 12:22 + index * 12] = light
    # потёки ржавчины
    for _ in range(6):
        x = random.integers(0, LOW)
        y0 = random.integers(0, LOW - 30)
        length = random.integers(10, 40)
        color[y0:y0 + length, x] = color[y0:y0 + length, x] * 0.7 + np.array([120, 60, 30]) * 0.3
    if stripe:
        band = (yy >= 104)
        diagonal = ((xx + yy) // 8) % 2 == 0
        color[band & diagonal] = [214, 172, 40]
        color[band & ~diagonal] = [34, 32, 30]
        color[104] = [20, 20, 20]
    return finish(color, 28)


def hazard(seed=9):
    """жёлто-чёрные наклонные полосы, потёртые."""
    random = rng(seed)
    yy, xx = np.mgrid[0:LOW, 0:LOW]
    diagonal = ((xx + yy) // 16) % 2 == 0
    color = np.where(diagonal[..., None], np.array([212, 170, 38]), np.array([36, 34, 32])).astype(float)
    wear = fft_noise(LOW, 1.0, seed) > 0.45
    color[wear] = color[wear] * 0.5 + np.array([90, 84, 74]) * 0.5
    color *= (0.9 + 0.2 * random.random((LOW, LOW)))[..., None]
    return finish(color, 16)


def rock(seed=11, tone=(128, 92, 62)):
    """бурая скала: «чешуя» из вытянутых граней с тёмными трещинами, светлая сторона сверху."""
    f1, f2, index = worley(LOW, 46, seed, stretch=0.7)
    random = rng(seed)
    edge = np.clip((f2 - f1) / 4.0, 0, 1)
    facet = 0.78 + 0.35 * random.random(index.max() + 1)
    lit = np.gradient(f1, axis=0)
    color = np.array(tone, float) * facet[index][..., None] * (0.85 + 0.25 * np.clip(-lit, -1, 1))[..., None]
    color *= (0.35 + 0.65 * edge)[..., None]
    color *= (1 + 0.1 * fft_noise(LOW, 1.2, seed + 1))[..., None]
    return finish(color, 24)


def rust(seed=13):
    """ржавый металл баков: вертикальные швы листов, заклёпки, пятна."""
    random = rng(seed)
    yy, xx = np.mgrid[0:LOW, 0:LOW]
    color = np.array([118, 74, 46], float) * np.ones((LOW, LOW, 1))
    blotch = fft_noise(LOW, 1.4, seed)
    color = color * (1 + 0.25 * blotch)[..., None]
    color[blotch > 0.3] = color[blotch > 0.3] * 0.6 + np.array([80, 82, 80]) * 0.4    # краска осталась
    for x0 in (0, 64):
        color[:, x0] = [40, 26, 20]
        color[:, x0 + 1] *= 1.3
        for y in range(4, LOW, 12):
            color[y, x0 + 4] = [170, 120, 80]
            color[y + 1, x0 + 5] = [36, 24, 18]
    color[62:66] *= 0.55
    color *= (0.9 + 0.2 * random.random((LOW, LOW)))[..., None]
    return finish(color, 24)


def bone(seed=15):
    """кость: желтовато-белая, с продольными тёмными прожилками и пятнами."""
    random = rng(seed)
    streak = fft_noise(LOW, 1.5, seed)
    streak = np.repeat(streak[:, :1], LOW, 1) * 0.4 + fft_noise(LOW, 1.1, seed + 1) * 0.6
    color = np.array([206, 194, 162], float) * (1 + 0.16 * streak)[..., None]
    pits = fft_noise(LOW, 0.4, seed + 2) > 0.62
    color[pits] *= 0.72
    color *= (0.93 + 0.12 * random.random((LOW, LOW)))[..., None]
    return finish(color, 18)


def lava(seed=17):
    """лава: раскалённая оранжевая масса, по ней плывут тёмные остывающие пластины корки
    с яркими трещинами между ними."""
    f1, f2, index = worley(LOW, 30, seed)
    random = rng(seed)
    edge = np.clip((f2 - f1) / 7.0, 0, 1)
    flow = fft_noise(LOW, 1.3, seed + 1)
    plate = (random.random(index.max() + 1) < 0.55)[index] & (edge > 0.35)
    hot = np.array([255, 206, 80])
    warm = np.array([246, 112, 24])
    crust = np.array([96, 30, 12])
    heat = np.clip(0.55 + 0.45 * flow, 0, 1)[..., None]
    color = warm * (1 - heat) * 0.9 + hot * heat
    color = np.where(plate[..., None], crust * (0.8 + 0.4 * edge[..., None]), color)
    cracks = (edge < 0.18)
    color[cracks] = hot
    return finish(color, 20)


def lava_glow(seed=19):
    """второй слой лавы (складывается со сдвигом): мягкие пятна жара."""
    field = np.clip(fft_noise(LOW, 1.6, seed) * 0.8 + 0.2, 0, 1)
    color = np.array([255, 140, 40]) * field[..., None]
    return finish(color, 16)


def moss(seed=21):
    """тёмный мох/трава под ногами (для цветовой карты рельефа)."""
    random = rng(seed)
    base = np.array([52, 70, 34], float)
    field = fft_noise(LOW, 1.0, seed)
    color = base * (1 + 0.35 * field)[..., None]
    dots = random.random((LOW, LOW)) > 0.86
    color[dots] *= 1.35
    return finish(color, 16)


def ash(seed=23):
    """бурая выжженная земля с пеплом."""
    random = rng(seed)
    base = np.array([96, 78, 58], float)
    field = fft_noise(LOW, 1.1, seed)
    color = base * (1 + 0.3 * field)[..., None]
    pebbles = random.random((LOW, LOW)) > 0.9
    color[pebbles] = color[pebbles] * 0.6 + np.array([140, 132, 120]) * 0.4
    return finish(color, 16)


def scorch(seed=25):
    """почерневшая земля у края лавы."""
    base = np.array([44, 34, 30], float)
    field = fft_noise(LOW, 1.2, seed)
    color = base * (1 + 0.4 * field)[..., None]
    return finish(color, 12)


def detail(seed=27):
    """мелкая деталь рельефа (умножается на цветовую карту, среднее около 128)."""
    random = rng(seed)
    field = fft_noise(LOW, 0.9, seed) * 0.5 + (random.random((LOW, LOW)) - 0.5) * 0.5
    value = 128 + 34 * field
    return finish(np.repeat(value[..., None], 3, 2), 12)


def textures():
    """все текстуры карты: имя -> PIL.Image 512 x 512"""
    return {
        'inf_stone': stone(1),
        'inf_stone_dark': stone(2, (92, 90, 86)),
        'inf_trim': stone_trim(3),
        'inf_brick': brick_veins(5),
        'inf_metal': metal_panels(7),
        'inf_metal_stripe': metal_panels(8, stripe=True),
        'inf_metal_dark': metal_panels(10, (70, 74, 78)),
        'inf_hazard': hazard(9),
        'inf_rock': rock(11),
        'inf_rock_dark': rock(12, (96, 66, 46)),
        'inf_rust': rust(13),
        'bone': bone(15),
        'inf_lava': lava(17),
        'inf_lava_glow': lava_glow(19),
        'inf_moss': moss(21),
        'inf_ash': ash(23),
        'inf_scorch': scorch(25),
        'inf_detail': detail(27),
    }


def preview(images, path):
    names = list(images)
    columns = 6
    tile = 256
    rows = (len(names) + columns - 1) // columns
    sheet = Image.new('RGB', (columns * tile, rows * (tile + 18)), (20, 20, 20))
    from PIL import ImageDraw
    draw = ImageDraw.Draw(sheet)
    for number, name in enumerate(names):
        x, y = number % columns * tile, number // columns * (tile + 18)
        sheet.paste(images[name].resize((tile, tile), Image.NEAREST), (x, y))
        draw.text((x + 4, y + tile + 2), name, fill=(230, 230, 230))
    sheet.save(path)


if __name__ == '__main__':
    folder = sys.argv[1] if len(sys.argv) > 1 else '/tmp/inferno_textures'
    os.makedirs(folder, exist_ok=True)
    images = textures()
    for name, image in images.items():
        image.save(os.path.join(folder, name + '.png'))
    preview(images, os.path.join(folder, 'preview.png'))
    print('textures:', len(images), '->', folder)
