"""Текстуры карты «Inferno»: свои, процедурные, в духе шутеров про ад, но с натуральной фактурой,
как у «Островов» (05.12.2026, вторая редакция; первая была крупными пикселями).

Каждая текстура строится из карты высот (блоки со скруглёнными краями, сколы, трещины, зерно,
поры) и цвета; высоты дают псевдо-освещение (свет сверху слева, как shade_relief у Островов) и
затенение в углублениях (швы, трещины). Бесшовные: шумы и раскладка блоков с переносом через край.

python3 make_inferno_textures.py <папка>   - сохранить все текстуры и лист предпросмотра

Нужны помощники make_map_islands (fft_noise, worley, soft, normalize, colorize): при отдельном
запуске модуль сам подставляет аргументы командной строки, которые тот читает при загрузке.
"""
import math, os, sys
import numpy as np
from PIL import Image

if __name__ == '__main__':
    _folder = sys.argv[1] if len(sys.argv) > 1 else '/tmp/inferno_textures'
    sys.argv = [sys.argv[0], _folder, _folder]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_map_islands as isl
from scipy import ndimage

fft_noise = isl.fft_noise
soft = isl.soft
normalize = isl.normalize
colorize = isl.colorize


def rng(seed):
    return np.random.default_rng(seed)


def blur(field, sigma):
    return ndimage.gaussian_filter(field, sigma, mode='wrap')


def relief(height, strength, ao_radius=6, ao_strength=1.0):
    """освещение рельефа (свет сверху слева) и затенение углублений: множитель цвета."""
    grad_y, grad_x = np.gradient(height)
    light = np.clip(1 - (grad_x + grad_y) * strength, 0.45, 1.6)
    hollow = np.clip(blur(height, ao_radius) - height, 0, None)
    occlusion = np.clip(1 - hollow * ao_strength, 0.35, 1)
    return light * occlusion


def wrap_distance(mask):
    """расстояние до ближайшей точки mask (True) с переносом через край."""
    tiled = np.tile(mask, (3, 3))
    distance = ndimage.distance_transform_edt(~tiled)
    height, width = mask.shape
    return distance[height:2 * height, width:2 * width]


def blocks(size, rows, min_len, max_len, seed, jitter=0.0):
    """кладка: номер блока, расстояние до шва (пиксели), число блоков; ряды со смещением."""
    random = rng(seed)
    ids = np.zeros((size, size), int)
    seams = np.zeros((size, size), bool)
    number = 0
    edges = np.linspace(0, size, rows + 1).astype(int)
    if jitter:
        inner = edges[1:-1] + (random.normal(0, jitter, rows - 1) * size / rows).astype(int)
        edges = np.concatenate([[0], np.sort(inner), [size]])
    for row in range(rows):
        y0, y1 = edges[row], edges[row + 1]
        x = int(random.integers(0, max_len))
        start = x
        while x < start + size:
            length = int(random.integers(min_len, max_len + 1))
            columns = np.arange(x, min(x + length, start + size)) % size
            ids[y0:y1, columns] = number
            seams[y0:y1, x % size] = True
            number += 1
            x += length
        seams[y0, :] = True
    return ids, wrap_distance(seams), number


def to_image(color):
    return Image.fromarray(np.clip(color, 0, 255).astype(np.uint8))


# ================================================================ камень

def stone(seed=1, tone=(126, 122, 114), size=1024):
    """крупные тёсаные блоки серого камня: скруглённые края, сколы, зерно и вкрапления, потёки
    копоти сверху вниз, ржавые пятна, тёмный мох в швах."""
    random = rng(seed)
    ids, distance, count = blocks(size, 5, 170, 340, seed, jitter=0.08)
    per_block = random.random(count)
    tilt = random.normal(0, 1, (count, 2))
    grain = fft_noise(size, 0.9, seed + 1)
    large = fft_noise(size, 1.8, seed + 2)
    yy, xx = np.mgrid[0:size, 0:size] / size
    # высота: плато блока со скруглённым краем (около 20 пикселей), неровный край (сколы)
    chip = soft(0.5, 0.85, normalize(fft_noise(size, 1.3, seed + 3))) * 22
    edge = np.clip(distance - 3 - chip * soft(34, 6, distance), 0, None)
    plateau = 1 - np.exp(-edge / 16.0)                 # подушка: край плавно скруглён
    bumps = fft_noise(size, 1.5, seed + 11)            # неровная тёсаная поверхность
    height = plateau * (1 + 0.05 * (tilt[ids][..., 0] * (xx - 0.5) + tilt[ids][..., 1] * (yy - 0.5)))
    height += (0.08 * bumps + 0.03 * grain) * plateau + 0.03 * large
    pits = soft(0.9, 0.96, normalize(fft_noise(size, 0.5, seed + 4))) * plateau
    height -= 0.06 * pits
    # трещины: тонкие линии по ячейкам
    f1, f2, _ = isl.worley(size, 7, seed + 5)
    crack = soft(2.2, 0.3, f2 - f1) * soft(0.6, 0.8, normalize(fft_noise(size, 1.4, seed + 6))) * plateau
    height -= 0.12 * crack
    # цвет
    base = np.array(tone, float)
    variation = 0.84 + 0.26 * per_block[ids] + 0.08 * large
    color = base * variation[..., None]
    speckle = soft(0.8, 0.95, normalize(fft_noise(size, 0.3, seed + 7)))
    color = color * (1 - 0.12 * speckle[..., None]) + np.array([170, 166, 156]) * 0.12 * speckle[..., None]
    color *= (0.92 + 0.12 * normalize(grain))[..., None]
    rust_amount = soft(0.8, 0.95, normalize(fft_noise(size, 1.5, seed + 8)))[..., None] * 0.35
    color = color * (1 - rust_amount) + np.array([120, 70, 42]) * rust_amount
    # потёки копоти: вертикально вытянутый шум
    streak = normalize(ndimage.gaussian_filter(fft_noise(size, 0.4, seed + 9), (40, 2), mode='wrap'))
    color *= (1 - 0.28 * soft(0.55, 0.95, streak))[..., None]
    # шов: тёмный раствор с мхом
    mortar = soft(4, 0, distance)
    moss_amount = soft(0.45, 0.7, normalize(fft_noise(size, 1.2, seed + 10)))
    mortar_color = np.array([40, 38, 34]) * (1 - moss_amount[..., None]) + np.array([42, 54, 28]) * moss_amount[..., None]
    color = color * (1 - mortar[..., None]) + mortar_color * mortar[..., None]
    color *= relief(height * 38, 1.0, 10, 3.0)[..., None]
    color *= (1 - 0.5 * crack)[..., None]
    return to_image(color)


def stone_trim(seed=3, size=512):
    """тёсаный светлый камень (обводы арок, пилястры, карнизы, колонны): ровный, без полос - он
    ложится и на вертикальные, и на изогнутые детали; мелкое зерно, следы скарпели (короткие
    косые штрихи), редкие сколы, пятна и копоть."""
    random = rng(seed)
    grain = fft_noise(size, 0.8, seed + 1)
    large = fft_noise(size, 1.7, seed + 2)
    strokes = np.zeros((size, size))
    for _ in range(900):
        x0, y0 = random.integers(0, size, 2)
        length = random.integers(5, 14)
        for step in range(length):
            strokes[(y0 + step) % size, (x0 + step) % size] = 1
    tooling = blur(strokes, 0.8)
    chip = soft(0.8, 0.93, normalize(fft_noise(size, 1.2, seed + 3)))
    f1, f2, _ = isl.worley(size, 4, seed + 4)
    crack = soft(1.6, 0.3, f2 - f1) * soft(0.7, 0.85, normalize(fft_noise(size, 1.4, seed + 5)))
    height = 0.03 * grain + 0.05 * large - 0.06 * tooling - 0.25 * chip - 0.3 * crack
    color = np.array([162, 152, 134], float) * (0.88 + 0.16 * normalize(large))[..., None]
    color *= (0.96 + 0.06 * normalize(grain))[..., None]
    stains = soft(0.6, 0.95, normalize(fft_noise(size, 1.4, seed + 6)))[..., None] * 0.3
    color = color * (1 - stains) + np.array([96, 82, 64]) * stains
    soot = normalize(ndimage.gaussian_filter(fft_noise(size, 0.5, seed + 7), (30, 3), mode='wrap'))
    color *= (1 - 0.25 * soft(0.55, 0.95, soot))[..., None]
    color *= relief(height * 18, 1.0, 4, 2.0)[..., None]
    color *= (1 - 0.45 * crack)[..., None]
    return to_image(color)


def brick_veins(seed=5, size=1024):
    """тёмный обожжённый кирпич с трещинами, в которых тлеет жар. Возвращает (цвет, свечение):
    свечение - отдельная текстура слоя, который складывается поверх (прожилки светятся и в тени)."""
    random = rng(seed)
    ids, distance, count = blocks(size, 16, 90, 150, seed)
    per_block = random.random(count)
    grain = fft_noise(size, 0.8, seed + 1)
    large = fft_noise(size, 1.8, seed + 2)
    chip = soft(0.6, 0.85, normalize(fft_noise(size, 1.0, seed + 3))) * 8
    edge = np.clip(distance - 4 - chip * soft(14, 4, distance), 0, None)
    plateau = 1 - np.exp(-edge / 7.0)
    height = plateau + (0.06 * grain + 0.06 * fft_noise(size, 1.3, seed + 6)) * plateau + 0.03 * large
    base = colorize(per_block[ids] * 0.7 + 0.3 * normalize(large),
                    [(0, (54, 44, 40)), (0.5, (78, 62, 54)), (1, (98, 76, 62))])
    color = base * (0.9 + 0.15 * normalize(grain))[..., None]
    burnt = soft(0.6, 0.9, normalize(fft_noise(size, 1.3, seed + 4)))[..., None]
    color = color * (1 - 0.4 * burnt)
    mortar = soft(5, 0, distance)
    color = color * (1 - mortar[..., None]) + np.array([34, 30, 28]) * mortar[..., None]
    color *= relief(height * 28, 1.0, 6, 3.0)[..., None]
    # прожилки: ветвящиеся трещины сверху вниз, сглаженные
    veins = np.zeros((size, size))
    for vein in range(3):
        x = float(vein * size / 3 + random.integers(0, size // 3))
        for y in range(size):
            x += random.normal(0, 1.6)
            column = int(x) % size
            veins[y, column] = 1
            if random.random() < 0.012:
                bx = float(column)
                direction = random.choice((-1, 1))
                for by in range(y, min(size, y + random.integers(30, 90))):
                    bx += direction * random.uniform(0.2, 1.4) + random.normal(0, 0.6)
                    veins[by, int(bx) % size] = 0.8
    core = np.clip(blur(veins, 1.2) * 3.0, 0, 1)
    halo = np.clip(blur(veins, 6) * 9, 0, 1)
    color *= (1 - 0.6 * halo)[..., None]
    color = color * (1 - core[..., None]) + np.array([60, 18, 8]) * core[..., None]
    glow = np.array([255, 150, 50]) * core[..., None] + np.array([200, 40, 10]) * (halo * 0.5)[..., None]
    return to_image(color), to_image(glow)


# ================================================================ металл

def metal_panels(seed=7, base=(96, 102, 104), size=512, stripe=False):
    """крашеная сталь: панели со швами, заклёпки, царапины, стёртая краска на краях, ржавые
    потёки от заклёпок, копоть; решётка вентиляции и лампочки на одной панели."""
    random = rng(seed)
    yy, xx = np.mgrid[0:size, 0:size]
    panel = 256
    local_x, local_y = xx % panel, yy % panel
    seam_distance = np.minimum(np.minimum(local_x, panel - local_x), np.minimum(local_y, panel - local_y))
    height = soft(1, 5, seam_distance).astype(float)
    rivets = np.zeros((size, size))
    for corner_y in range(0, size, panel):
        for corner_x in range(0, size, panel):
            for offset in range(14, panel, 34):
                for point in ((corner_x + offset, corner_y + 10), (corner_x + offset, corner_y + panel - 10),
                              (corner_x + 10, corner_y + offset), (corner_x + panel - 10, corner_y + offset)):
                    rivets[point[1] % size, point[0] % size] = 1
    bump = np.clip(blur(rivets, 2.2) * 40, 0, 1)
    height += 0.6 * bump
    vent = (xx > 300) & (xx < 470) & (yy > 320) & (yy < 470)
    slats = ((yy - 320) % 14) < 7
    height -= 0.8 * (vent & slats)
    grain = fft_noise(size, 0.7, seed + 1)
    large = fft_noise(size, 1.7, seed + 2)
    paint = np.array(base, float) * (0.9 + 0.14 * normalize(large))[..., None]
    paint *= (0.96 + 0.06 * normalize(grain))[..., None]
    if stripe:
        band = yy % size > size - 72
        diagonal = ((xx + yy) // 36) % 2 == 0
        paint[band & diagonal] = [196, 158, 44]
        paint[band & ~diagonal] = [40, 38, 34]
    wear = soft(0.62, 0.8, normalize(fft_noise(size, 1.1, seed + 3)) + 0.25 * soft(14, 2, seam_distance))
    bare = np.array([150, 150, 146]) * (0.9 + 0.2 * normalize(grain))[..., None]
    color = paint * (1 - wear[..., None]) + bare * wear[..., None]
    scratches = np.zeros((size, size))
    for _ in range(140):
        x0, y0 = random.integers(0, size, 2)
        angle = random.uniform(0, math.pi)
        length = random.integers(8, 40)
        for step in range(length):
            scratches[int(y0 + step * math.sin(angle)) % size, int(x0 + step * math.cos(angle)) % size] = 1
    color = color + 50 * np.clip(blur(scratches, 0.5) * 2, 0, 1)[..., None]
    rust_source = blur(rivets, 1.5) * 30 + soft(4, 0, seam_distance) * (random.random((size, size)) > 0.985)
    rust_amount = ndimage.gaussian_filter(np.clip(rust_source, 0, 1), (1, 1), mode='wrap')
    for _ in range(5):
        rust_amount = np.maximum(rust_amount, np.roll(rust_amount, 6, axis=0) * 0.9)
    rust_amount = np.clip(rust_amount * soft(0.3, 0.7, normalize(fft_noise(size, 1.0, seed + 4))), 0, 1)[..., None] * 0.6
    color = color * (1 - rust_amount) + np.array([118, 62, 30]) * rust_amount
    grime = soft(0.5, 1.0, normalize(fft_noise(size, 1.4, seed + 5)))[..., None] * 0.3
    color *= (1 - grime)
    if not stripe:
        for index, light in enumerate(((70, 220, 90), (230, 60, 40), (70, 220, 90))):
            center = (60 + index * 40, 60)
            disk = np.hypot(xx - center[0], yy - center[1]) < 9
            color[disk] = light
            height += 0.4 * (np.hypot(xx - center[0], yy - center[1]) < 11)
    color *= relief(height * 26, 1.0, 4, 2.0)[..., None]
    color[vent & slats] *= 0.35
    return to_image(color)


def hazard(seed=9, size=512):
    """жёлто-чёрные полосы краской по стали: стёрто, копоть, рельеф краёв краски."""
    yy, xx = np.mgrid[0:size, 0:size]
    diagonal = ((xx + yy) // 64) % 2 == 0
    paint = np.where(diagonal[..., None], np.array([202, 160, 40]), np.array([38, 36, 32])).astype(float)
    grain = fft_noise(size, 0.7, seed)
    wear = soft(0.6, 0.78, normalize(fft_noise(size, 1.1, seed + 1)))
    bare = np.array([128, 126, 120]) * (0.9 + 0.2 * normalize(grain))[..., None]
    color = paint * (1 - wear[..., None]) + bare * wear[..., None]
    color *= (0.92 + 0.1 * normalize(grain))[..., None]
    grime = soft(0.45, 1.0, normalize(fft_noise(size, 1.5, seed + 2)))[..., None] * 0.35
    color *= (1 - grime)
    height = (1 - wear) * 0.3 + 0.03 * grain
    color *= relief(height * 30, 1.0, 3, 1.5)[..., None]
    return to_image(color)


def rust(seed=13, size=512):
    """ржавые листы баков: вертикальные швы с заклёпками, отслоившаяся краска, потёки."""
    yy, xx = np.mgrid[0:size, 0:size]
    seam = np.minimum(xx % 256, 256 - xx % 256)
    height = soft(1, 6, seam) + 0.4 * soft(3, 1, np.minimum(yy % 256, 256 - yy % 256))
    rivets = np.zeros((size, size))
    for x0 in (8, 248, 264, 504):
        rivets[np.arange(10, size, 24), x0 % size] = 1
    height = height + 0.6 * np.clip(blur(rivets, 2) * 40, 0, 1)
    flakes = soft(0.45, 0.6, normalize(fft_noise(size, 1.3, seed)))
    paint = np.array([84, 92, 86]) * (0.9 + 0.15 * normalize(fft_noise(size, 1.6, seed + 1)))[..., None]
    rust_color = colorize(normalize(fft_noise(size, 0.9, seed + 2)), [(0, (70, 36, 20)), (0.5, (122, 66, 34)),
                                                                      (1, (160, 92, 46))])
    color = paint * (1 - flakes[..., None]) + rust_color * flakes[..., None]
    height = height + 0.25 * (1 - flakes)
    streak = soft(0.6, 1, normalize(ndimage.gaussian_filter(fft_noise(size, 0.4, seed + 3), (36, 2), mode='wrap')))
    color = color * (1 - 0.3 * streak[..., None]) + np.array([110, 56, 28]) * 0.3 * streak[..., None]
    color *= relief(height * 24, 1.0, 4, 2.0)[..., None]
    return to_image(color)


# ================================================================ скала, кость, лава, земля

def rock(seed=11, palette=((52, 34, 26), (96, 62, 42), (138, 94, 62), (168, 122, 84)), size=1024):
    """бурая вулканическая скала: пласты, глыбы с трещинами, мелкие трещины, зерно, сажа."""
    warp = (fft_noise(size, 1.6, seed + 10) * 40, fft_noise(size, 1.6, seed + 11) * 26)
    f1, f2, cell = isl.worley(size, 6, seed, cells_y=11, warp=warp)
    g1, g2, _ = isl.worley(size, 18, seed + 20, warp=(warp[0] * 0.5, warp[1] * 0.5))
    local = rng(seed + 1)
    cell_tone = local.random(cell.max() + 1)[cell]
    cracks = soft(5.0, 0.8, f2 - f1)
    fine = soft(2.4, 0.4, g2 - g1) * soft(0.4, 0.7, normalize(fft_noise(size, 1.2, seed + 12)))
    y = np.arange(size)[:, None] / size
    detail_field = fft_noise(size, 1.0, seed + 2)
    strata = np.sin((y * 14 + fft_noise(size, 1.8, seed + 3) * 1.4) * 2 * np.pi) * 0.5 + 0.5
    height = 0.45 * soft(0, 60, f2 - f1) + 0.2 * cell_tone + 0.2 * detail_field + 0.15 * strata - 0.2 * fine
    tone = normalize(0.4 * cell_tone + 0.35 * detail_field + 0.25 * strata)
    color = colorize(tone, [(0, palette[0]), (0.35, palette[1]), (0.7, palette[2]), (1, palette[3])])
    color *= relief(height * 30, 1.0, 10, 2.5)[..., None]
    color *= (1 - 0.6 * cracks - 0.35 * fine)[..., None]
    soot = soft(0.6, 0.95, normalize(fft_noise(size, 1.3, seed + 4)))[..., None] * 0.35
    color *= (1 - soot)
    return to_image(color)


def bone(seed=15, size=512):
    """кость: желтоватая, продольные волокна, поры, трещины, грязь в углублениях."""
    fibres = ndimage.gaussian_filter(fft_noise(size, 0.6, seed), (1, 14), mode='wrap')
    large = fft_noise(size, 1.6, seed + 1)
    pores = soft(0.85, 0.92, normalize(fft_noise(size, 0.2, seed + 2)))
    f1, f2, _ = isl.worley(size, 5, seed + 3)
    cracks = soft(1.8, 0.3, f2 - f1) * soft(0.65, 0.8, normalize(fft_noise(size, 1.4, seed + 4)))
    height = 0.2 * normalize(fibres) + 0.3 * normalize(large) - 0.3 * pores - 0.4 * cracks
    color = colorize(normalize(0.6 * normalize(large) + 0.4 * normalize(fibres)),
                     [(0, (150, 132, 100)), (0.5, (196, 182, 148)), (1, (222, 212, 182))])
    dirt = soft(0.55, 0.9, normalize(fft_noise(size, 1.2, seed + 5)))[..., None] * 0.35
    color = color * (1 - dirt) + np.array([96, 76, 52]) * dirt
    color *= relief(height * 22, 1.0, 4, 2.0)[..., None]
    color *= (1 - 0.5 * cracks)[..., None]
    return to_image(color)


def lava(seed=17, size=1024):
    """лава: раскалённая масса (жёлтое в оранжевое), по ней остывшие тёмные пластины с яркими
    трещинами между ними; без резких краёв."""
    warp = (fft_noise(size, 1.7, seed + 1) * 50, fft_noise(size, 1.7, seed + 2) * 50)
    warp = (warp[0] * 2.2, warp[1] * 2.2)
    f1, f2, cell = isl.worley(size, 5, seed, warp=warp)
    local = rng(seed + 3)
    plate_choice = local.random(cell.max() + 1)[cell] < 0.4
    flow = normalize(ndimage.gaussian_filter(fft_noise(size, 1.2, seed + 4), (4, 22), mode='wrap'))
    seam = soft(12, 1, f2 - f1) * plate_choice
    crust = plate_choice * soft(8, 40, f2 - f1) * soft(0.25, 0.6, normalize(fft_noise(size, 1.5, seed + 6)))
    heat = np.clip(0.5 + 0.5 * flow - 0.9 * crust + 0.5 * seam, 0, 1)
    color = colorize(heat, [(0, (46, 14, 8)), (0.25, (120, 28, 8)), (0.5, (220, 76, 14)), (0.75, (255, 150, 40)),
                            (1, (255, 230, 140))])
    crust_detail = normalize(fft_noise(size, 0.8, seed + 5))
    color *= (1 - 0.25 * crust[..., None] * crust_detail[..., None])
    return to_image(color)


def lava_glow(seed=19, size=512):
    field = np.clip(normalize(fft_noise(size, 1.6, seed)) * 1.2 - 0.2, 0, 1)
    return to_image(np.array([255, 140, 40]) * field[..., None] * 0.8)


def moss(seed=21, size=512):
    """тёмный мох и редкая сухая трава по земле."""
    large = normalize(fft_noise(size, 1.8, seed))
    mid = normalize(fft_noise(size, 1.1, seed + 1))
    fine = fft_noise(size, 0.5, seed + 2)
    color = colorize(0.5 * large + 0.5 * mid, [(0, (34, 44, 22)), (0.5, (54, 68, 32)), (1, (84, 92, 44))])
    color *= (0.85 + 0.3 * normalize(fine))[..., None]
    random = rng(seed + 3)
    blades = np.zeros((size, size))
    for _ in range(1400):
        x, y = random.integers(0, size, 2)
        length = random.integers(4, 12)
        lean = random.uniform(-0.6, 0.6)
        for step in range(length):
            blades[(y - step) % size, int(x + step * lean) % size] = 1
    color = color * (1 - 0.5 * blades[..., None]) + np.array([118, 112, 66]) * 0.5 * blades[..., None]
    color *= relief(blur(mid, 2) * 10, 1.0, 3, 1.0)[..., None]
    return to_image(color)


def ash(seed=23, size=512):
    """бурая выжженная земля: пепел, камешки с тенью, трещины."""
    large = normalize(fft_noise(size, 1.7, seed))
    fine = fft_noise(size, 0.6, seed + 1)
    color = colorize(large, [(0, (64, 50, 38)), (0.5, (96, 78, 58)), (1, (122, 104, 82))])
    color *= (0.88 + 0.24 * normalize(fine))[..., None]
    f1, f2, cell = isl.worley(size, 40, seed + 2)
    pebble = soft(7, 2, f1) * (rng(seed + 3).random(cell.max() + 1)[cell] < 0.08) * 0.6
    height = pebble * 0.6 + 0.1 * fine
    stone_color = colorize(normalize(fine), [(0, (78, 66, 54)), (1, (124, 110, 92))])
    color = color * (1 - pebble[..., None]) + stone_color * pebble[..., None]
    g1, g2, _ = isl.worley(size, 9, seed + 4)
    cracks = soft(1.5, 0.3, g2 - g1) * soft(0.5, 0.75, large)
    color *= (1 - 0.45 * cracks)[..., None]
    color *= relief(height * 12, 1.0, 3, 2.0)[..., None]
    return to_image(color)


def scorch(seed=25, size=512):
    """почерневшая растрескавшаяся земля у края лавы."""
    f1, f2, _ = isl.worley(size, 14, seed)
    cracks = soft(2.5, 0.3, f2 - f1)
    large = normalize(fft_noise(size, 1.5, seed + 1))
    color = colorize(large, [(0, (26, 20, 18)), (1, (66, 52, 44))])
    color *= (1 - 0.6 * cracks)[..., None]
    height = soft(0, 14, f2 - f1)
    color *= relief(height * 6, 1.0, 3, 1.0)[..., None]
    return to_image(color)


def detail(seed=27, size=512):
    """мелкая деталь рельефа (умножается на цветовую карту, среднее около 128)."""
    field = fft_noise(size, 0.9, seed) * 0.6 + fft_noise(size, 0.4, seed + 1) * 0.4
    value = 128 + 30 * field
    return to_image(np.repeat(value[..., None], 3, 2))


def coals(seed=29, size=256):
    """тлеющие угли в чаше жаровни (светятся сами, без освещения)."""
    f1, f2, cell = isl.worley(size, 10, seed)
    heat = np.clip(soft(8, 1, f2 - f1) * 1.2 + 0.3 * normalize(fft_noise(size, 1.2, seed + 1)), 0, 1)
    color = colorize(heat, [(0, (30, 12, 8)), (0.5, (170, 50, 12)), (0.8, (255, 140, 40)), (1, (255, 220, 120))])
    return to_image(color)


def fire_frames(count=8, width=256, height=512, seed=41):
    """кадры пламени: основание внизу, язык вверх, мягкие края, все края кадра чёрные (кадр
    складывается с картинкой, чёрное прозрачно)."""
    frames = []
    yy, xx = np.mgrid[0:height, 0:width] + 0.5
    up = 1 - yy / height                         # 0 внизу, 1 вверху
    across = (xx - width / 2) / (width / 2)
    for frame in range(count):
        phase = frame / count * 2 * math.pi
        turbulence = ndimage.gaussian_filter(rng(seed + frame).normal(0, 1, (height, width)), (18, 8))
        turbulence /= np.abs(turbulence).max()
        sway = 0.12 * np.sin(up * 7 + phase) * up
        offset = across - sway - 0.25 * turbulence * up
        half_width = 0.75 * (1 - up) ** 0.6 * (0.85 + 0.15 * np.sin(phase + up * 5))
        body = np.clip(1 - np.abs(offset) / np.maximum(half_width, 1e-3), 0, 1)
        flame = body ** 0.8 * soft(0.0, 0.12, up) * soft(1.0, 0.55 + 0.1 * np.sin(phase * 2), up)
        flame = np.clip(flame * (1 + 0.35 * turbulence), 0, 1)
        color = colorize(flame, [(0, (0, 0, 0)), (0.2, (110, 20, 0)), (0.45, (230, 90, 10)), (0.7, (255, 170, 50)),
                                 (1, (255, 240, 170))])
        fade = soft(0, 0.08, xx / width) * soft(1, 0.92, xx / width) * soft(1, 0.95, yy / height)
        frames.append(to_image(color * fade[..., None]))
    return frames


def glow_halo(size=128):
    """мягкое круглое свечение (спрайт вокруг пламени)."""
    yy, xx = np.mgrid[0:size, 0:size] + 0.5
    radius = np.hypot(xx - size / 2, yy - size / 2) / (size / 2)
    value = np.clip(1 - radius, 0, 1) ** 2.2
    return to_image(np.array([255, 120, 30]) * value[..., None] * 0.7)


def textures():
    """все текстуры карты: имя -> PIL.Image"""
    brick, brick_glow = brick_veins(5)
    return {
        'inf_stone': stone(1),
        'inf_stone_dark': stone(2, (92, 88, 84)),
        'inf_trim': stone_trim(3),
        'inf_brick': brick,
        'inf_brick_glow': brick_glow,
        'inf_metal': metal_panels(7),
        'inf_metal_stripe': metal_panels(8, stripe=True),
        'inf_metal_dark': metal_panels(10, (64, 68, 70)),
        'inf_hazard': hazard(9),
        'inf_rock': rock(11),
        'inf_rock_dark': rock(12, ((36, 24, 20), (70, 46, 34), (104, 70, 48), (130, 92, 64))),
        'inf_rust': rust(13),
        'bone': bone(15),
        'inf_lava': lava(17),
        'inf_lava_glow': lava_glow(19),
        'inf_moss': moss(21),
        'inf_ash': ash(23),
        'inf_scorch': scorch(25),
        'inf_detail': detail(27),
        'inf_coals': coals(29),
        'inf_halo': glow_halo(),
    }


def preview(images, path):
    from PIL import ImageDraw
    names = list(images)
    columns = 6
    tile = 300
    rows = (len(names) + columns - 1) // columns
    sheet = Image.new('RGB', (columns * tile, rows * (tile + 18)), (20, 20, 20))
    draw = ImageDraw.Draw(sheet)
    for number, name in enumerate(names):
        x, y = number % columns * tile, number // columns * (tile + 18)
        sheet.paste(images[name].convert('RGB').resize((tile, tile), Image.LANCZOS), (x, y))
        draw.text((x + 4, y + tile + 2), name, fill=(230, 230, 230))
    sheet.save(path)


if __name__ == '__main__':
    folder = _folder
    os.makedirs(folder, exist_ok=True)
    images = textures()
    for name, image in images.items():
        image.save(os.path.join(folder, name + '.png'))
    for number, frame in enumerate(fire_frames()):
        frame.save(os.path.join(folder, f'fire{number + 1}.png'))
    preview(images, os.path.join(folder, 'preview.png'))
    print('textures:', len(images), '->', folder)
