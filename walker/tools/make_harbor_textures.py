"""Текстуры карты «Harbor» в духе Ultima Online: рисованные, тёплые, с подробным деревом.
Всё своё, процедурное (из игры ничего не взято).

python3 make_harbor_textures.py <папка>   - сохранить все текстуры и лист предпросмотра

Функции возвращают PIL.Image (RGB) 512 x 512 (бесшовные); генератор карты (make_map_harbor.py)
берёт их через textures(). Дерево: брёвна с корой, сучками и конопаткой между венцами, торцы с
годовыми кольцами, доски с волокном, щелями и гвоздями, настил, солома слоями, дранка,
красная черепица, ящики и бочки; камень: кладка, брусчатка, серая скала; рельеф: трава, земля,
песок, дно; вода, парус, кора, хвоя, листва, свечение врат.
"""
import math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SIZE = 512


def rng(seed):
    return np.random.default_rng(seed)


def fft_noise(beta, seed, width=SIZE, height=SIZE, stretch=(1.0, 1.0)):
    """бесшовный шум со спектром 1/f^beta, в -1..1; stretch (x, y) вытягивает рисунок."""
    random = rng(seed)
    fy = np.fft.fftfreq(height)[:, None] * stretch[1]
    fx = np.fft.fftfreq(width)[None, :] * stretch[0]
    radius = np.sqrt(fx * fx + fy * fy)
    radius[0, 0] = 1
    spectrum = (random.normal(size=(height, width)) + 1j * random.normal(size=(height, width))) / radius ** beta
    spectrum[0, 0] = 0
    field = np.real(np.fft.ifft2(spectrum))
    return field / (np.abs(field).max() + 1e-9)


def worley(cells, seed, width=SIZE, height=SIZE, jitter=1.0, grid=None):
    """расстояние до ближайшей и второй точки (бесшовно) и номер клетки. grid=(nx, ny) -
    точки по сетке со сдвигом (ровнее, как брусчатка)."""
    random = rng(seed)
    if grid:
        nx, ny = grid
        points = []
        for j in range(ny):
            for i in range(nx):
                points.append(((i + 0.5 + (random.random() - 0.5) * jitter + (0.5 if j % 2 else 0)) * width / nx,
                               (j + 0.5 + (random.random() - 0.5) * jitter * 0.6) * height / ny))
        points = np.array(points)
    else:
        points = random.random((cells, 2)) * [width, height]
    yy, xx = np.mgrid[0:height, 0:width] + 0.5
    best = np.full((height, width), 1e9)
    second = np.full((height, width), 1e9)
    index = np.zeros((height, width), int)
    for number, (px, py) in enumerate(points):
        dx = np.abs(xx - px)
        dx = np.minimum(dx, width - dx)
        dy = np.abs(yy - py)
        dy = np.minimum(dy, height - dy)
        distance = np.hypot(dx, dy)
        closer = distance < best
        second = np.where(closer, best, np.minimum(second, distance))
        index = np.where(closer, number, index)
        best = np.minimum(best, distance)
    return best, second, index


def smooth(edge0, edge1, value):
    t = np.clip((value - edge0) / (edge1 - edge0), 0, 1)
    return t * t * (3 - 2 * t)


def mix(a, b, weight):
    weight = np.asarray(weight, dtype=float)
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if weight.ndim and weight.shape[-1:] != (3,) and (a.shape[-1:] == (3,) or b.shape[-1:] == (3,)):
        weight = weight[..., None]
    return a * (1 - weight) + b * weight


def image(color):
    return Image.fromarray(np.clip(color, 0, 255).astype(np.uint8))


def tint(field, dark, light):
    """поле 0..1 -> цвет между dark и light"""
    return mix(np.array(dark, float)[None, None], np.array(light, float)[None, None], np.clip(field, 0, 1))


def grain_field(seed, along_x=True, rings=11.0, wobble=0.12):
    """волокно древесины: вытянутые полосы с волнистостью (бесшовно)."""
    width = height = SIZE
    yy, xx = np.mgrid[0:height, 0:width] / SIZE
    warp = fft_noise(1.6, seed, stretch=(0.25, 1.0) if along_x else (1.0, 0.25))
    fine = fft_noise(1.0, seed + 1, stretch=(0.08, 1.0) if along_x else (1.0, 0.08))
    across = yy if along_x else xx
    lines = np.sin((across * rings * 2 * np.pi) + warp * wobble * 40) * 0.5 + 0.5
    streaks = fine * 0.5 + 0.5
    return lines, streaks


# ================================================================ дерево

def fibres(seed, along_x=True, scale=0.02):
    """волокна древесины: длинные полосы и тонкие тёмные жилки вдоль (бесшовно), 0..1."""
    stretch = (scale, 1.0) if along_x else (1.0, scale)
    broad = fft_noise(1.5, seed, stretch=stretch) * 0.5 + 0.5
    fine = fft_noise(0.9, seed + 1, stretch=stretch)
    veins = smooth(0.05, 0.0, np.abs(fine)) * 0.6 + smooth(0.02, 0.0, np.abs(fft_noise(1.2, seed + 2, stretch=stretch))) * 0.5
    return broad, np.clip(veins, 0, 1)


def logs(seed=1, count=8, base=(138, 94, 54)):
    """стена из горизонтальных брёвен: count венцов на высоту текстуры, каждое бревно - цилиндр
    (блик сверху, глубокая тень снизу), волокно и тёмные жилки вдоль, местами кора, сучки,
    тёмная конопатка (мох и глина) в щелях между венцами."""
    random = rng(seed)
    height = SIZE // count
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    band = (yy // height).astype(int)
    v = (yy % height) / height                         # 0 - верх бревна, 1 - низ
    broad, veins = fibres(seed + 3)
    bark_noise = fft_noise(0.9, seed + 5) * 0.5 + 0.5
    bark_field = fft_noise(2.0, seed + 6, stretch=(0.35, 1.0))
    bark_patches = bark_field[(band * height + height // 2) % SIZE, (xx.astype(int) + band * 97) % SIZE]
    tones = random.uniform(0.86, 1.1, count)
    warm = random.uniform(-0.06, 0.06, count)
    tone = np.array(base, float)[None, None] * tones[band][..., None]
    tone[..., 0] *= 1 + warm[band]
    tone[..., 2] *= 1 - warm[band]
    wood = tone * (0.8 + 0.3 * broad)[..., None] * (1 - 0.35 * veins)[..., None]
    # цилиндр: свет сверху-спереди, блик в верхней трети, тень внизу
    normal_z = (0.5 - v) * 2
    facing = np.sqrt(np.clip(1 - normal_z ** 2, 0, 1))
    light = 0.18 + 0.95 * np.clip(0.6 * normal_z + 0.75 * facing, 0, 1.2)
    highlight = np.exp(-((v - 0.3) / 0.1) ** 2) * 0.22
    wood = wood * light[..., None] + np.array([255, 220, 170]) * highlight[..., None] * 0.35
    # кора: тёмные шершавые полосы у верха и низа и пятна
    edge = np.minimum(v, 1 - v)
    bark_mask = smooth(0.2, 0.08, edge + 0.07 * bark_patches) * smooth(-0.15, 0.35, bark_patches)
    bark_mask = np.maximum(bark_mask, smooth(0.55, 0.75, bark_patches) * 0.8)
    bark_color = np.array([74, 54, 38]) * (0.65 + 0.5 * bark_noise)[..., None] * light[..., None]
    wood = mix(wood, bark_color, np.clip(bark_mask, 0, 1) * 0.85)
    color = wood
    # сучки: тёмные овалы с кольцом
    for _ in range(22):
        number = random.integers(0, count)
        cx = random.uniform(0, SIZE)
        cy = number * height + height * random.uniform(0.3, 0.65)
        rx, ry = random.uniform(5, 10), random.uniform(3, 5.5)
        dx = (xx - cx + SIZE / 2) % SIZE - SIZE / 2
        distance = np.sqrt((dx / rx) ** 2 + ((yy - cy) / ry) ** 2)
        knot = smooth(1.0, 0.4, distance)
        ring = smooth(1.7, 1.1, distance) * (1 - knot)
        color = color * (1 - 0.6 * knot[..., None]) * (1 - 0.2 * ring[..., None])
    # конопатка между венцами: тёмная, с зеленоватым мхом
    gap = smooth(0.08, 0.0, v) + smooth(0.92, 1.0, v)
    moss = fft_noise(1.3, seed + 9) * 0.5 + 0.5
    chink = mix(np.array([40, 33, 26]), np.array([58, 66, 36]), moss * 0.7)
    color = mix(color, chink * (0.75 + 0.35 * moss)[..., None], np.clip(gap, 0, 1) * 0.95)
    # тень от верхнего бревна на верх нижнего
    color *= (1 - 0.35 * smooth(0.2, 0.0, v))[..., None]
    return image(color)


def log_end(seed=2, base=(168, 124, 80)):
    """торец бревна: годовые кольца, трещины от середины, тёмная кора по краю (рисунок по кругу
    на всю текстуру - для крышек брёвен и столбов)."""
    random = rng(seed)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    cx = cy = SIZE / 2
    radius = np.hypot(xx - cx, yy - cy) / (SIZE / 2)
    angle = np.arctan2(yy - cy, xx - cx)
    wobble = fft_noise(1.7, seed) * 0.05
    rings = np.sin((radius + wobble) * 46) * 0.5 + 0.5
    color = np.array(base, float)[None, None] * (0.78 + 0.22 * rings)[..., None]
    color *= (1.05 - 0.25 * radius)[..., None]
    for _ in range(5):                                  # трещины от середины
        crack_angle = random.uniform(-np.pi, np.pi)
        difference = np.abs((angle - crack_angle + np.pi) % (2 * np.pi) - np.pi)
        crack = smooth(0.03, 0.0, difference * radius * 4) * smooth(0.05, 0.25, radius) * smooth(0.9, 0.6, radius)
        color *= (1 - 0.6 * crack)[..., None]
    bark = smooth(0.86, 0.94, radius)
    color = mix(color, np.array([64, 46, 32]) * (0.8 + 0.3 * rings)[..., None], bark)
    return image(color)


def bark(seed=3, base=(118, 104, 90)):
    """кора ствола (05.12.2026, третья версия: светлее и глубже): серо-коричневые пластины,
    разделённые глубокими тёмными бороздами вдоль ствола (гребни шума, вытянутого вдоль u),
    поперечные разрывы пластин, рельеф освещён сбоку, лишайник и мох пятнами."""
    yy = np.mgrid[0:SIZE, 0:SIZE][0] + 0.5
    phase = yy / SIZE * 2 * math.pi * 9 + 3.2 * fft_noise(1.4, seed, stretch=(1.0, 0.12)) \
        + 1.2 * fft_noise(1.1, seed + 1, stretch=(1.0, 0.3))
    ridges = np.abs(np.sin(phase / 2)) * (0.85 + 0.3 * (fft_noise(1.3, seed + 4, stretch=(1.0, 0.3)) * 0.5 + 0.5))
    breaks = smooth(0.0, 0.05, np.abs(fft_noise(1.7, seed + 5, stretch=(0.35, 1.0))))
    plate = smooth(0.18, 0.5, ridges) * (0.55 + 0.45 * breaks)
    rough = fft_noise(1.1, seed + 2)
    height = plate * 30 + rough * 2.0
    light = relief_light(height, strength=0.8, azimuth=180.0, elevation=35.0)
    value = (0.25 + 0.95 * light) * (0.42 + 0.58 * plate)
    color = np.array(base, float)[None, None] * value[..., None]
    color *= (0.85 + 0.3 * (fft_noise(1.5, seed + 3) * 0.5 + 0.5))[..., None]
    lichen = smooth(0.62, 0.84, fft_noise(1.5, seed + 4) * 0.5 + 0.5) * plate
    color = mix(color, np.array([150, 156, 120]) * value[..., None], lichen * 0.5)
    moss = smooth(0.7, 0.9, fft_noise(1.7, seed + 6) * 0.5 + 0.5) * (1 - plate)
    color = mix(color, np.array([70, 88, 48]) * (0.6 + 0.5 * value)[..., None], moss * 0.35)
    return image(color)


def logwood(seed=36, base=(150, 116, 80)):
    """бревно без коры (сруб, жерди): волокна вдоль (u) с рельефом, глубокие трещины усушки,
    сучки с тёмным ободком, следы топора поперёк, серое выветривание, остатки коры пятнами."""
    random = rng(seed)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    broad, veins = fibres(seed, along_x=True, scale=0.025)
    cracks = smooth(0.016, 0.0, np.abs(fft_noise(1.4, seed + 5, stretch=(0.04, 1.0)))) * \
        smooth(0.35, 0.65, fft_noise(1.8, seed + 6, stretch=(0.3, 1.0)) * 0.5 + 0.5)
    adze = (np.sin(xx / SIZE * 2 * math.pi * 9 + fft_noise(1.6, seed + 9) * 3) * 0.5 + 0.5) * 0.5
    height = broad * 3 + veins * -2 + cracks * -9 + adze * 2.5 + fft_noise(0.7, seed + 10) * 1.2
    knots = np.zeros_like(height)
    for _ in range(10):
        cx, cy = random.uniform(0, SIZE), random.uniform(0, SIZE)
        rx, ry = random.uniform(7, 13), random.uniform(5, 9)
        dx = (xx - cx + SIZE / 2) % SIZE - SIZE / 2
        dy = (yy - cy + SIZE / 2) % SIZE - SIZE / 2
        distance = np.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)
        knots = np.maximum(knots, smooth(1.0, 0.45, distance))
        height += smooth(1.9, 1.0, distance) * smooth(0.8, 1.05, distance) * 3 - smooth(0.9, 0.3, distance) * 2
    light = relief_light(height, strength=0.9, azimuth=100.0, elevation=40.0)
    color = np.array(base, float)[None, None] * (0.78 + 0.3 * broad)[..., None] * (1 - 0.35 * veins)[..., None]
    color *= (0.55 + 0.6 * light)[..., None]
    color *= (1 - 0.65 * cracks)[..., None]
    color *= (1 - 0.5 * knots)[..., None]
    weather = smooth(0.15, 0.75, fft_noise(1.7, seed + 7) * 0.5 + 0.5) * 0.5
    gray = color.mean(axis=2, keepdims=True) * np.array([1.04, 1.03, 1.0])
    color = mix(color, gray, weather)
    bark_left = smooth(0.8, 0.9, fft_noise(1.2, seed + 8, stretch=(0.3, 1.0)) * 0.5 + 0.5)
    color = mix(color, np.array([78, 62, 48]) * (0.7 + 0.4 * light)[..., None], bark_left * 0.8)
    return image(color).transpose(Image.ROTATE_90)       # волокна вдоль u (вдоль бревна)


def stake(seed=38, base=(176, 160, 136)):
    """кол частокола (по образцу): ошкуренное серо-бежевое дерево, волокна вдоль кола, сучки,
    трещины; рисунок на весь кол: v = 0 - острие, v = 1 - низ; снизу на треть - тёмная мокрая
    полоса с неровной границей и рыжими подтёками; у острия - светлые срезы топора."""
    random = rng(seed)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    broad, veins = fibres(seed, along_x=True, scale=0.03)
    cracks = smooth(0.014, 0.0, np.abs(fft_noise(1.4, seed + 5, stretch=(0.04, 1.0)))) * \
        smooth(0.4, 0.7, fft_noise(1.8, seed + 6, stretch=(0.3, 1.0)) * 0.5 + 0.5)
    height = broad * 3 - veins * 2 - cracks * 8 + fft_noise(0.7, seed + 10) * 1.5
    for _ in range(4):
        cx, cy = random.uniform(0, SIZE), random.uniform(SIZE * 0.25, SIZE * 0.75)
        rx, ry = random.uniform(9, 14), random.uniform(10, 16)
        dx = (xx - cx + SIZE / 2) % SIZE - SIZE / 2
        distance = np.sqrt((dx / rx) ** 2 + ((yy - cy) / ry) ** 2)
        height += smooth(1.6, 0.9, distance) * 3 - smooth(0.8, 0.2, distance) * 2.5
        veins = np.maximum(veins, smooth(1.0, 0.75, distance) * smooth(0.5, 0.75, distance))
    light = relief_light(height, strength=0.9, azimuth=180.0, elevation=40.0)
    color = np.array(base, float)[None, None] * (0.8 + 0.25 * broad)[..., None] * (1 - 0.4 * veins)[..., None]
    color *= (0.6 + 0.5 * light)[..., None] * (1 - 0.6 * cracks)[..., None]
    warm = smooth(0.4, 0.9, fft_noise(1.6, seed + 7) * 0.5 + 0.5)
    color = mix(color, color * np.array([1.08, 0.98, 0.8]), warm * 0.5)
    edge = SIZE * 0.68 + fft_noise(1.4, seed + 11)[0][None, :].repeat(SIZE, 0) * SIZE * 0.05 \
        + fft_noise(0.8, seed + 12) * SIZE * 0.02
    wet = smooth(-12, 18, yy - edge)
    rust = smooth(0.45, 0.85, fft_noise(1.5, seed + 13, stretch=(1.0, 0.2)) * 0.5 + 0.5)
    dark = color * np.array([0.6, 0.52, 0.44])
    dark = mix(dark, np.array([120, 78, 46]) * (0.5 + 0.5 * light)[..., None], rust * 0.4)
    color = mix(color, dark, wet)
    cut = smooth(SIZE * 0.1, 0, yy) * 0.25
    color = mix(color, np.array([206, 186, 150]) * (0.7 + 0.4 * light)[..., None], cut)
    return image(color)


def fieldstone(seed=37):
    """камень сухой кладки и стоячих камней: серый с тёплым оттенком, зерно, лишайник."""
    color = np.array(cliff(seed, base=(150, 146, 138)), float)
    lichen = smooth(0.66, 0.86, fft_noise(1.3, seed + 3) * 0.5 + 0.5)
    color = mix(color, color * np.array([1.05, 1.1, 0.8]), lichen * 0.5)
    return image(color)


# ================================================================ листва и ветки (RGBA, альфа-тест)

def _finish_rgba(canvas, size, seed):
    """уменьшение с сглаживанием; альфа - жёстче (под alphaFunc GE128), цвет под краем
    продлевается наружу, чтобы при фильтрации не было тёмной каймы."""
    from scipy import ndimage
    picture = canvas.resize(size, Image.LANCZOS)
    array = np.array(picture, float)
    alpha = array[..., 3] / 255.0
    alpha = np.clip((alpha - 0.5) * 2.2 + 0.5, 0, 1)
    inside = alpha > 0.3
    if inside.any():
        _, (rows, cols) = ndimage.distance_transform_edt(~inside, return_indices=True)
        array[..., :3] = array[rows, cols, :3]
    array[..., 3] = alpha * 255
    return Image.fromarray(np.clip(array, 0, 255).astype(np.uint8), 'RGBA')


def fir_spray(seed=40, width=512, height=256):
    """ветка ели (как у ели на образце): стебель слева направо с изгибом вниз, побеги в стороны
    и вперёд, все в коротких хвоинках; концы светлее (молодой прирост), к стволу темнее."""
    random = rng(seed)
    scale = 2
    W, H = width * scale, height * scale
    canvas = Image.new('RGBA', (W, H), (40, 70, 34, 0))
    draw = ImageDraw.Draw(canvas)

    def needles(points, thickness, tone_start, tone_end, density):
        for index in range(len(points) - 1):
            (x0, y0), (x1, y1) = points[index], points[index + 1]
            share = index / max(1, len(points) - 2)
            tone = tone_start + (tone_end - tone_start) * share
            segment = math.hypot(x1 - x0, y1 - y0)
            for _ in range(int(segment * density)):
                t = random.random()
                px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                angle = math.atan2(y1 - y0, x1 - x0) + random.choice((-1, 1)) * random.uniform(0.5, 1.3)
                length = thickness * random.uniform(0.7, 1.2)
                light = tone * random.uniform(0.75, 1.2)
                col = (int(min(255, 30 * light + 14 * share)), int(min(255, 60 * light + 22 * share)),
                       int(min(255, 28 * light + 4 * share)), 255)
                draw.line([(px, py), (px + math.cos(angle) * length, py + math.sin(angle) * length)], fill=col, width=3)

    # главный стебель
    stem = [(W * 0.02 + W * 0.96 * t, H * 0.5 + H * 0.12 * t * t + random.uniform(-3, 3)) for t in np.linspace(0, 1, 24)]
    draw.line(stem, fill=(70, 50, 34, 255), width=6)
    shoots = []
    for t in np.linspace(0.08, 0.92, 15):
        bx, by = W * 0.02 + W * 0.96 * t, H * 0.5 + H * 0.12 * t * t
        for side in (-1, 1):
            length = W * (0.22 - 0.12 * t) * random.uniform(0.8, 1.2)
            angle = side * random.uniform(0.45, 0.75)
            points = [(bx + math.cos(angle) * length * u, by + math.sin(angle) * length * u * 1.6 + length * 0.12 * u * u)
                      for u in np.linspace(0, 1, 8)]
            shoots.append(points)
    for points in shoots:
        draw.line(points, fill=(66, 48, 32, 255), width=3)
        needles(points, 20, 0.8, 1.35, 1.3)
    needles(stem, 24, 0.7, 1.4, 1.2)
    return _finish_rgba(canvas, (width, height), seed)


def pine_tuft(seed=41, size=512):
    """пучки длинной хвои (горная сосна, кусты): из нижней середины веером вверх побеги, на
    концах густые кисти длинных игл."""
    random = rng(seed)
    S = size * 2
    canvas = Image.new('RGBA', (S, S), (50, 84, 40, 0))
    draw = ImageDraw.Draw(canvas)
    for _ in range(22):
        angle = -math.pi / 2 + random.uniform(-1.25, 1.25)
        length = S * random.uniform(0.25, 0.46)
        x0, y0 = S / 2 + random.uniform(-30, 30), S * 0.97
        x1, y1 = x0 + math.cos(angle) * length, y0 + math.sin(angle) * length
        draw.line([(x0, y0), (x1, y1)], fill=(84, 62, 40, 255), width=7)
        for _ in range(170):
            t = random.uniform(0.35, 1.0)
            px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            needle_angle = angle + random.normal(0, 0.75)
            needle = random.uniform(30, 70) * (0.6 + 0.4 * t)
            light = random.uniform(0.65, 1.3) * (0.75 + 0.35 * t)
            col = (int(min(255, 40 * light)), int(min(255, 92 * light)), int(min(255, 44 * light)), 255)
            draw.line([(px, py), (px + math.cos(needle_angle) * needle, py + math.sin(needle_angle) * needle)], fill=col,
                      width=3)
    return _finish_rgba(canvas, (size, size), seed)


def leaf_cluster(seed=42, size=512, base=(70, 112, 44), small=False):
    """гроздь листвы (как крона дерева на образце UO): много листьев внахлёст, округлая
    неровная форма, к низу и к краю темнее, светлые листья сверху."""
    random = rng(seed)
    S = size * 2
    canvas = Image.new('RGBA', (S, S), tuple(int(c * 0.6) for c in base) + (0,))
    draw = ImageDraw.Draw(canvas)
    lobes = [(S / 2 + random.uniform(-0.18, 0.18) * S, S / 2 + random.uniform(-0.15, 0.15) * S, S * random.uniform(0.18, 0.3))
             for _ in range(6)]
    count = 11000 if small else 4200
    leaf = (9, 16) if small else (14, 26)
    for _ in range(count):
        cx, cy, radius = lobes[random.integers(len(lobes))]
        r = radius * math.sqrt(random.random())
        a = random.uniform(0, 2 * math.pi)
        x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
        if not (12 < x < S - 12 and 12 < y < S - 12):
            continue
        height_share = 1 - y / S
        edge = r / radius
        light = (0.55 + 0.6 * height_share) * (1.05 - 0.35 * edge) * random.uniform(0.75, 1.25)
        col = (int(min(255, base[0] * light)), int(min(255, base[1] * light)), int(min(255, base[2] * light)), 255)
        length = random.uniform(*leaf)
        angle = random.uniform(0, math.pi)
        dx, dy = math.cos(angle) * length / 2, math.sin(angle) * length / 2
        nx, ny = -dy * 0.45, dx * 0.45
        draw.polygon([(x - dx, y - dy), (x + nx, y + ny), (x + dx, y + dy), (x - nx, y - ny)], fill=col)
    # редкие веточки
    for _ in range(14):
        cx, cy, radius = lobes[random.integers(len(lobes))]
        a = random.uniform(0, 2 * math.pi)
        draw.line([(cx, cy), (cx + math.cos(a) * radius * 0.8, cy + math.sin(a) * radius * 0.8)], fill=(70, 54, 38, 255),
                  width=4)
    return _finish_rgba(canvas, (size, size), seed)


def foliage_textures():
    """листва с альфой (TGA): имя -> RGBA"""
    return {
        'hb_fir': fir_spray(40),
        'hb_pinetuft': pine_tuft(41),
        'hb_oakleaves': leaf_cluster(42, base=(72, 114, 42)),
        'hb_bushleaves': leaf_cluster(43, base=(84, 120, 46), small=True),
        'hb_fernleaves': leaf_cluster(44, base=(96, 132, 52), small=True),
    }


def planks(seed=4, count=8, vertical=True, base=(124, 94, 64), weathered=0.25, nails=True):
    """доски: count досок на ширину (vertical) или высоту; у каждой свой тон, волокно с
    жилками вдоль, сучки, тёмная щель с тенью, стыки досок на разной высоте, гвозди у стыков."""
    random = rng(seed)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    across, along = (xx, yy) if vertical else (yy, xx)
    width = SIZE / count
    board = (across // width).astype(int)
    u = (across % width) / width
    tones = random.uniform(0.84, 1.12, count)
    warm = random.uniform(-0.05, 0.05, count)
    color = np.array(base, float)[None, None] * tones[board][..., None]
    color[..., 0] *= 1 + warm[board]
    color[..., 2] *= 1 - warm[board]
    broad, veins = fibres(seed + 3, along_x=not vertical, scale=0.03)
    color *= (0.8 + 0.3 * broad)[..., None] * (1 - 0.3 * veins)[..., None]
    # стыки досок (поперёк) на случайной высоте у каждой
    seam_at = random.uniform(0, SIZE, count)
    seam_distance = np.abs((along - seam_at[board] + SIZE / 2) % SIZE - SIZE / 2)
    seam = smooth(2.5, 0.5, seam_distance)
    color *= (1 - 0.65 * seam)[..., None]
    # сучки
    for _ in range(10):
        number = random.integers(0, count)
        c_across = (number + random.uniform(0.3, 0.7)) * width
        c_along = random.uniform(0, SIZE)
        r_across, r_along = random.uniform(3.5, 6), random.uniform(6, 11)
        d_along = (along - c_along + SIZE / 2) % SIZE - SIZE / 2
        distance = np.sqrt(((across - c_across) / r_across) ** 2 + (d_along / r_along) ** 2)
        knot = smooth(1.0, 0.3, distance)
        ring = smooth(1.8, 1.1, distance) * (1 - knot)
        color *= (1 - 0.55 * knot - 0.15 * ring)[..., None]
    # щели между досками: тёмные, с тенью слева и светлой фаской справа
    gap = smooth(0.05, 0.0, u) + smooth(0.965, 1.0, u)
    shade = 1 - 0.2 * smooth(0.22, 0.04, u) + 0.1 * smooth(0.85, 0.95, u)
    color *= shade[..., None]
    color = mix(color, np.array([26, 20, 16]), np.clip(gap, 0, 1) * 0.92)
    # выветривание: серебристо-серый налёт пятнами
    weather = smooth(0.15, 0.75, fft_noise(1.6, seed + 8) * 0.5 + 0.5) * weathered
    gray = color.mean(axis=2, keepdims=True) * np.array([1.06, 1.04, 1.02])
    color = mix(color, gray, weather)
    if nails:
        for number in range(count):
            for offset in (-8, 8):
                for side in (0.3, 0.7):
                    c_across = (number + side) * width
                    c_along = (seam_at[number] + offset) % SIZE
                    d_along = (along - c_along + SIZE / 2) % SIZE - SIZE / 2
                    distance = np.hypot(across - c_across, d_along)
                    color = mix(color, np.array([48, 46, 46]), smooth(2.4, 1.4, distance) * 0.85)
    return image(color)


def thatch(seed=5, rows=6, base=(178, 146, 86)):
    """солома слоями: короткие штрихи соломин сверху вниз, ряды внахлёст (тень под краем
    каждого ряда), выгоревшие и потемневшие пряди."""
    random = rng(seed)
    scale = 2                                           # рисуем вдвое крупнее и уменьшаем
    big = SIZE * scale
    canvas = Image.new('RGB', (big, big), tuple(int(c * 0.55) for c in base))
    draw = ImageDraw.Draw(canvas)
    row_height = big / rows
    for row in range(rows):
        top = row * row_height
        for _ in range(9000):
            x = random.uniform(-20, big + 20)
            y = top + random.uniform(-0.25, 0.85) * row_height
            length = random.uniform(0.35, 0.7) * row_height
            slant = random.normal(0, 0.12)
            tone = random.uniform(0.6, 1.2)
            if random.random() < 0.08:
                tone *= 0.65                            # тёмная прядь
            col = tuple(int(min(255, c * tone)) for c in base)
            end = (x + slant * length, y + length)
            for shift in (-big, 0, big):
                draw.line([(x + shift, y), (end[0] + shift, end[1])], fill=col, width=random.choice((2, 2, 3)))
                if y < 0 or end[1] > big:
                    draw.line([(x + shift, y + (big if y < 0 else -big)), (end[0] + shift, end[1] + (big if y < 0 else -big))],
                              fill=col, width=2)
    canvas = canvas.filter(ImageFilter.GaussianBlur(0.7)).resize((SIZE, SIZE), Image.LANCZOS)
    color = np.array(canvas, float)
    yy = (np.mgrid[0:SIZE, 0:SIZE][0] + 0.5) % (SIZE / rows) / (SIZE / rows)
    # край ряда внизу светлый (концы соломин), под ним тень следующего ряда
    color *= (0.72 + 0.4 * smooth(0.0, 0.9, yy) - 0.25 * smooth(0.12, 0.0, yy))[..., None]
    patches = fft_noise(1.8, seed + 2) * 0.5 + 0.5
    color = mix(color, color * np.array([0.78, 0.8, 0.7]), smooth(0.55, 0.8, patches) * 0.6)
    return image(color)


def shingles(seed=6, rows=10, base=(118, 108, 96), red=False):
    """кровля: дранка (серо-бурая) или черепица (красная, полукруглая); ряды внахлёст со
    смещением, тень под нижним краем, у каждой плитки свой тон."""
    random = rng(seed)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    row_height = SIZE / rows
    row = (yy // row_height).astype(int)
    v = (yy % row_height) / row_height
    color = np.zeros((SIZE, SIZE, 3))
    widths = 22 if red else 0
    noise = fft_noise(1.1, seed + 3)
    for number in range(rows):
        mask = row == number
        shift = random.uniform(0, 60)
        if red:
            tile_width = SIZE / 16
            cells = ((xx[mask] + shift + (tile_width / 2 if number % 2 else 0)) // tile_width).astype(int)
            u = ((xx[mask] + shift + (tile_width / 2 if number % 2 else 0)) % tile_width) / tile_width
            tones = random.uniform(0.78, 1.12, 64)
            hue = random.normal(0, 8, (64, 3))
            tone = np.array(base)[None] * tones[cells % 64][:, None] + hue[cells % 64]
            # полукруглая черепица: свет по сечению
            curve = np.sin(u * np.pi)
            light = 0.55 + 0.55 * curve - 0.2 * (1 - curve) ** 4
            local = tone * light[:, None]
            edge = smooth(0.06, 0.0, np.minimum(u, 1 - u)) * 0.5
            local *= (1 - edge)[:, None]
        else:
            boundaries = np.cumsum(random.uniform(26, 52, 40))
            positions = (xx[mask] + shift) % boundaries[-1] if False else (xx[mask] + shift)
            cells = np.searchsorted(boundaries, positions % boundaries[min(len(boundaries) - 1, 18)])
            tones = random.uniform(0.75, 1.15, 64)
            tone = np.array(base)[None] * tones[cells % 64][:, None]
            # волокно дранки вдоль ската
            fibre = np.sin(xx[mask] * 0.9 + noise[mask] * 6) * 0.5 + 0.5
            local = tone * (0.9 + 0.1 * fibre)[:, None]
            left = np.concatenate([[0], boundaries])[cells % len(boundaries)]
            gap_distance = np.abs(positions % boundaries[min(len(boundaries) - 1, 18)] - left)
            local *= (1 - 0.6 * smooth(2.0, 0.0, gap_distance))[:, None]
        color[mask] = local
    # тень над нижним краем ряда и светлый край
    color *= (0.62 + 0.45 * smooth(0.0, 0.75, v) - 0.12 * smooth(0.9, 1.0, v))[..., None]
    moss = smooth(0.6, 0.85, fft_noise(1.7, seed + 9) * 0.5 + 0.5)
    color = mix(color, color * np.array([0.7, 0.82, 0.6]), moss * (0.3 if red else 0.5))
    return image(color * (0.95 + 0.08 * noise[..., None]))


def crate(seed=8, base=(150, 112, 70)):
    """боковина ящика: рама из досок по краю, косая перекладина, доски внутри."""
    color = np.array(planks(seed, count=6, vertical=False, base=base, weathered=0.15, nails=False), float)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    frame = 56
    border = np.minimum(np.minimum(xx, SIZE - xx), np.minimum(yy, SIZE - yy))
    brace = np.abs(xx - yy) / math.sqrt(2)
    frame_mask = smooth(frame + 1, frame - 1, border)
    brace_mask = smooth(frame * 0.55 + 1, frame * 0.55 - 1, brace) * (1 - frame_mask)
    wood = np.array(planks(seed + 1, count=3, vertical=True, base=np.array(base) * 1.08, weathered=0.1, nails=False),
                    float)
    color = mix(color, wood, frame_mask)
    color = mix(color, np.array(planks(seed + 2, count=1, vertical=False, base=np.array(base) * 1.04, nails=False),
                                float), brace_mask)
    # тени у рамы и перекладины
    edge = smooth(4, 0, np.abs(border - frame)) + smooth(4, 0, np.abs(brace - frame * 0.55)) * (1 - frame_mask)
    color *= (1 - 0.45 * np.clip(edge, 0, 1))[..., None]
    outer = smooth(5, 0, border)
    color *= (1 - 0.5 * outer)[..., None]
    for cx, cy in ((frame / 2, frame / 2), (SIZE - frame / 2, frame / 2), (frame / 2, SIZE - frame / 2),
                   (SIZE - frame / 2, SIZE - frame / 2)):
        head = smooth(5, 3, np.hypot(xx - cx, yy - cy))
        color = mix(color, np.array([60, 58, 56]), head * 0.9)
    return image(color)


def barrel(seed=9, base=(140, 96, 58)):
    """бочка (бок): вертикальные клёпки, два тёмных железных обруча с заклёпками."""
    color = np.array(planks(seed, count=12, vertical=True, base=base, weathered=0.1, nails=False), float)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    for center in (SIZE * 0.17, SIZE * 0.83):
        hoop = smooth(20, 17, np.abs(yy - center))
        rust = fft_noise(1.2, seed + int(center)) * 0.5 + 0.5
        iron = mix(np.array([58, 56, 56]), np.array([110, 70, 40]), rust * 0.45)
        iron = iron * (0.85 + 0.3 * smooth(0, 17, center - yy + 17))[..., None]
        color = mix(color, iron, hoop)
        color *= (1 - 0.35 * smooth(6, 0, np.abs(np.abs(yy - center) - 20)))[..., None]
    return image(color)


def deck(seed=10):
    """настил пирса и палуб: горизонтальные доски, выветренные."""
    return planks(seed, count=8, vertical=False, base=(132, 108, 80), weathered=0.4)


def hay(seed=11):
    """сено: спутанные соломины без рядов."""
    random = rng(seed)
    canvas = Image.new('RGB', (SIZE, SIZE), (150, 124, 62))
    draw = ImageDraw.Draw(canvas)
    for _ in range(14000):
        x, y = random.uniform(0, SIZE), random.uniform(0, SIZE)
        angle = random.uniform(0, np.pi)
        length = random.uniform(8, 26)
        tone = random.uniform(0.7, 1.25)
        col = tuple(int(min(255, c * tone)) for c in (196, 166, 92))
        dx, dy = math.cos(angle) * length, math.sin(angle) * length
        for sx in (-SIZE, 0, SIZE):
            for sy in (-SIZE, 0, SIZE):
                draw.line([(x + sx, y + sy), (x + dx + sx, y + dy + sy)], fill=col, width=1)
    return canvas.filter(ImageFilter.GaussianBlur(0.4))


def log_pile(seed=12):
    """торцы брёвен поленницы: плотно уложенные круглые торцы с кольцами, кора по краю,
    тёмные щели между ними."""
    random = rng(seed)
    best, second, index = worley(0, seed, grid=(6, 6), jitter=0.35)
    border = (second - best) / 2
    tones = random.uniform(0.82, 1.15, 64)
    rings = np.sin(best * 1.25 + index * 1.7) * 0.5 + 0.5
    color = np.array([180, 136, 88])[None, None] * (tones[index % 64] * (0.8 + 0.2 * rings))[..., None]
    color *= (1.08 - 0.004 * best)[..., None]
    color = mix(color, np.array([72, 52, 36]), smooth(9, 5, border))
    color = mix(color, np.array([24, 18, 14]), smooth(3, 1, border))
    return image(color)


def masonry(seed=13, base=(150, 148, 140), rows=7):
    """каменная кладка: ряды блоков разной высоты и длины, раствор, фаски (свет сверху-слева)."""
    random = rng(seed)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    heights = random.uniform(0.75, 1.25, rows)
    heights = heights / heights.sum() * SIZE
    tops = np.concatenate([[0], np.cumsum(heights)])
    row = np.clip(np.searchsorted(tops, yy, side='right') - 1, 0, rows - 1)
    color = np.zeros((SIZE, SIZE, 3))
    edge = np.full((SIZE, SIZE), 99.0)
    light = np.zeros((SIZE, SIZE))
    noise = fft_noise(1.4, seed + 2)
    speck = fft_noise(0.6, seed + 3)
    for number in range(rows):
        mask = row == number
        lengths = random.uniform(70, 150, 12)
        bounds = np.concatenate([[0], np.cumsum(lengths)])
        shift = random.uniform(0, 100)
        positions = (xx[mask] + shift) % SIZE
        bounds = bounds * SIZE / bounds[np.searchsorted(bounds, SIZE)] if bounds[-1] > SIZE else bounds
        cell = np.clip(np.searchsorted(bounds, positions, side='right') - 1, 0, len(bounds) - 2)
        tones = random.uniform(0.8, 1.12, 16)
        warm = random.uniform(-0.04, 0.04, 16)
        local = np.array(base, float)[None] * tones[cell][:, None]
        local[:, 0] *= 1 + warm[cell]
        local[:, 2] *= 1 - warm[cell]
        left = positions - bounds[cell]
        right = bounds[cell + 1] - positions
        top = yy[mask] - tops[number]
        bottom = tops[number + 1] - yy[mask]
        edge[mask] = np.minimum(np.minimum(left, right), np.minimum(top, bottom))
        light[mask] = smooth(8, 0, top) * 0.25 + smooth(8, 0, left) * 0.12 - smooth(8, 0, bottom) * 0.3 - smooth(8, 0, right) * 0.15
        color[mask] = local
    rough = relief_light(fft_noise(1.3, seed + 6) * 18, strength=1.0)
    color *= (1 + light + 0.08 * noise + 0.05 * speck)[..., None] * (0.82 + 0.3 * rough)[..., None]
    mortar = smooth(3.5, 1.5, edge + noise * 1.5)
    color = mix(color, np.array([118, 114, 104]) * (0.9 + 0.1 * speck[..., None]), mortar)
    moss = smooth(0.62, 0.85, fft_noise(1.8, seed + 5) * 0.5 + 0.5) * smooth(6, 2, edge)
    color = mix(color, np.array([84, 100, 60]), moss * 0.6)
    return image(color)


def cobble(seed=14, base=(140, 136, 128)):
    """брусчатка: округлые камни (клетки Вороного), тёмные швы, свет на выпуклостях."""
    random = rng(seed)
    best, second, index = worley(0, seed, grid=(11, 11), jitter=0.7)
    border = (second - best) / 2
    tones = random.uniform(0.74, 1.12, 256)
    warm = random.uniform(-0.05, 0.05, 256)
    color = np.array(base, float)[None, None] * tones[index % 256][..., None]
    color[..., 0] *= 1 + warm[index % 256]
    color[..., 2] *= 1 - warm[index % 256]
    color *= (0.92 + 0.12 * (fft_noise(0.7, seed + 6) * 0.5 + 0.5))[..., None]
    dome = smooth(0, 14, border)
    color *= (0.62 + 0.45 * dome)[..., None]
    noise = fft_noise(0.8, seed + 2)
    color *= (0.94 + 0.08 * noise)[..., None]
    gap = smooth(2.5, 0.5, border)
    color = mix(color, np.array([62, 58, 52]), gap)
    grass = smooth(0.66, 0.86, fft_noise(1.7, seed + 4) * 0.5 + 0.5) * smooth(5, 1, border)
    return image(mix(color, np.array([78, 104, 52]), grass * 0.8))


def relief_light(height, strength=3.0, azimuth=135.0, elevation=40.0):
    """освещённость рельефа height (бесшовно): свет сверху-слева."""
    gy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * strength
    gx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * strength
    normal = np.stack([-gx, gy, np.ones_like(height)], axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    a, e = math.radians(azimuth), math.radians(elevation)
    light = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
    return np.clip(normal @ light, 0, 1)


def cliff(seed=15, base=(134, 134, 136)):
    """серая скала, как в Ultima Online: крупные грани, освещённые сверху-слева, тёмные
    расселины, вертикальные потёки, мелкая зернистость."""
    ridged = 0
    for octave, (beta, weight) in enumerate(((2.3, 1.0), (1.9, 0.5), (1.5, 0.25))):
        field = fft_noise(beta, seed + octave, stretch=(1.0, 0.55))
        ridged = ridged + weight * (1 - np.abs(field))
    facets = np.round(ridged * 7) / 7 * 0.6 + ridged * 0.4      # ступени - грани
    height = facets * 40
    light = relief_light(height, strength=1.0)
    crevice = smooth(0.62, 0.35, ridged / ridged.max())
    streaks = fft_noise(1.1, seed + 7, stretch=(1.0, 0.07)) * 0.5 + 0.5
    grain = fft_noise(0.4, seed + 8)
    value = 0.38 + 0.78 * light
    value *= 1 - 0.45 * crevice
    value *= 0.88 + 0.16 * streaks
    value *= 1 + 0.06 * grain
    color = np.array(base, float)[None, None] * value[..., None]
    tone = fft_noise(2.0, seed + 9) * 0.5 + 0.5
    color = mix(color, color * np.array([1.06, 1.0, 0.9]), tone * 0.6)
    lichen = smooth(0.7, 0.9, fft_noise(1.6, seed + 10) * 0.5 + 0.5) * (1 - crevice)
    return image(mix(color, color * np.array([0.9, 1.05, 0.75]), lichen * 0.5))


def boulder(seed=16):
    return cliff(seed, base=(140, 138, 134))


def plaster(seed=17, base=(214, 204, 182)):
    """штукатурка: тёплая белая с пятнами и потёками."""
    noise = fft_noise(1.5, seed)
    fine = fft_noise(0.7, seed + 1)
    drips = fft_noise(1.2, seed + 2, stretch=(1.0, 0.15)) * 0.5 + 0.5
    color = np.array(base, float)[None, None] * (0.9 + 0.06 * noise + 0.04 * fine)[..., None]
    color *= (1 - 0.12 * smooth(0.6, 0.9, drips))[..., None]
    return color


def timber(seed=18):
    """фахверк: штукатурка между тёмными брусьями - верхний и нижний брус, стойки, раскосы."""
    color = plaster(seed)
    beam = np.array(planks(seed + 1, count=4, vertical=True, base=(84, 58, 38), weathered=0.05, nails=False), float)
    beam_h = np.array(planks(seed + 2, count=4, vertical=False, base=(84, 58, 38), weathered=0.05, nails=False), float)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    width = 34
    horizontal = smooth(width / 2 + 1, width / 2 - 1, np.minimum(np.abs(yy - width / 2), np.abs(yy - (SIZE - width / 2))))
    horizontal = np.maximum(horizontal, smooth(width / 2 + 1, width / 2 - 1, np.abs(yy - SIZE / 2)))
    vertical = smooth(width / 2 + 1, width / 2 - 1, np.minimum(np.abs(xx - width / 2), np.abs(xx - (SIZE - width / 2))))
    vertical = np.maximum(vertical, smooth(width / 2 + 1, width / 2 - 1, np.abs(xx - SIZE / 2)))
    # раскосы в нижних полях: от углов к середине
    braces = np.zeros_like(xx)
    for x0, y0, x1, y1 in ((0, SIZE, SIZE / 2, SIZE / 2), (SIZE, SIZE, SIZE / 2, SIZE / 2)):
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        distance = np.abs((xx - x0) * dy - (yy - y0) * dx) / length
        t = ((xx - x0) * dx + (yy - y0) * dy) / length ** 2
        braces = np.maximum(braces, smooth(width / 2.4 + 1, width / 2.4 - 1, distance) * (t > 0) * (t < 1))
    color = mix(color, beam_h, horizontal)
    color = mix(color, beam, np.clip(vertical * (1 - horizontal), 0, 1))
    color = mix(color, beam, np.clip(braces * (1 - horizontal) * (1 - vertical), 0, 1))
    frame = np.clip(horizontal + vertical + braces, 0, 1)
    shadow = smooth(8, 0, np.abs(frame - 0.5) * 30) * (1 - frame)
    color *= (1 - 0.3 * shadow)[..., None]
    return image(color)


# ================================================================ рельеф

def grass(seed=19):
    """сочная трава: два зелёных тона пятнами, мелкие стебли, редкие жёлтые цветки."""
    random = rng(seed)
    big = fft_noise(1.9, seed) * 0.5 + 0.5
    mid = fft_noise(1.3, seed + 1) * 0.5 + 0.5
    blades = fft_noise(0.5, seed + 2, stretch=(1.0, 0.35)) * 0.5 + 0.5
    color = tint(big, (56, 92, 34), (96, 132, 50))
    color *= (0.82 + 0.25 * mid + 0.12 * blades)[..., None]
    flowers = (random.random((SIZE, SIZE)) < 0.00025)
    flowers = np.array(Image.fromarray((flowers * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))) > 0
    color[flowers] = np.array([220, 200, 90])
    return image(color)


def dirt(seed=20):
    """утоптанная земля дорог."""
    big = fft_noise(1.7, seed) * 0.5 + 0.5
    fine = fft_noise(0.6, seed + 1) * 0.5 + 0.5
    pebbles = smooth(0.82, 0.9, fft_noise(0.4, seed + 2) * 0.5 + 0.5)
    color = tint(big, (104, 84, 58), (140, 116, 82)) * (0.86 + 0.2 * fine)[..., None]
    return image(mix(color, np.array([150, 144, 132]), pebbles * 0.7))


def sand(seed=21):
    """песок пляжа: светлый, мелкое зерно, полосы ряби."""
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] / SIZE
    warp = fft_noise(1.8, seed) * 0.6
    ripples = np.sin((yy * 18 + warp * 4) * 2 * np.pi) * 0.5 + 0.5
    fine = fft_noise(0.3, seed + 1) * 0.5 + 0.5
    big = fft_noise(1.9, seed + 2) * 0.5 + 0.5
    color = tint(big, (190, 170, 128), (222, 204, 160)) * (0.9 + 0.08 * ripples + 0.1 * fine)[..., None]
    return image(color)


def seabed(seed=22):
    big = fft_noise(1.8, seed) * 0.5 + 0.5
    fine = fft_noise(0.6, seed + 1) * 0.5 + 0.5
    weed = smooth(0.6, 0.8, fft_noise(1.4, seed + 2) * 0.5 + 0.5)
    color = tint(big, (120, 112, 86), (160, 150, 116)) * (0.88 + 0.15 * fine)[..., None]
    return image(mix(color, np.array([60, 84, 48]), weed * 0.7))


def detail(seed=23):
    """мелкая деталь рельефа (серая около 128): умножается на цветовую карту."""
    fine = fft_noise(0.5, seed) * 0.5 + 0.5
    mid = fft_noise(1.0, seed + 1) * 0.5 + 0.5
    value = 128 + (fine - 0.5) * 50 + (mid - 0.5) * 30
    return image(np.repeat(value[..., None], 3, axis=2))


# ================================================================ вода, парус, листва, врата

def water(seed=24):
    """море: глубокий синий, мелкая рябь - светлые гребешки и тёмные впадины чёрточками."""
    big = fft_noise(1.9, seed) * 0.5 + 0.5
    waves = fft_noise(1.1, seed + 1, stretch=(0.45, 1.0))
    small = fft_noise(0.8, seed + 2, stretch=(0.35, 1.0))
    crests = smooth(0.35, 0.7, waves) * 0.7 + smooth(0.45, 0.8, small) * 0.5
    troughs = smooth(-0.3, -0.7, waves)
    color = tint(big, (20, 48, 98), (30, 70, 128))
    color = color * (1 - 0.4 * troughs)[..., None] + np.array([90, 130, 180]) * np.clip(crests, 0, 1)[..., None] * 0.55
    return image(color)


def water_foam(seed=25):
    """пена прибоя (сложением): белые пятна по шуму."""
    foam = smooth(0.25, 0.7, fft_noise(1.1, seed, stretch=(0.5, 1.0)) * 0.5 + 0.5)
    lace = smooth(0.02, 0.0, np.abs(fft_noise(1.3, seed + 1)))
    value = np.clip(foam * 0.5 + lace * 0.6, 0, 1) * 200
    return image(np.repeat(value[..., None], 3, axis=2))


def sail(seed=26):
    """парусина: кремовая, полотнища с швами, плетение."""
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    weave = (np.sin(xx * 2.2) * np.sin(yy * 2.2)) * 0.5 + 0.5
    stains = fft_noise(1.7, seed) * 0.5 + 0.5
    color = tint(stains, (198, 182, 150), (232, 220, 192)) * (0.95 + 0.05 * weave)[..., None]
    seams = smooth(3, 0, np.abs((xx % 128) - 64))
    color *= (1 - 0.18 * seams)[..., None]
    return image(color)


def needles(seed=27):
    """хвоя: тёмно-зелёная, короткие штрихи иголок в разные стороны."""
    random = rng(seed)
    canvas = Image.new('RGB', (SIZE, SIZE), (26, 52, 30))
    draw = ImageDraw.Draw(canvas)
    for _ in range(26000):
        x, y = random.uniform(0, SIZE), random.uniform(0, SIZE)
        angle = random.uniform(0, np.pi) * 0.6 + np.pi * 0.2
        length = random.uniform(5, 12)
        tone = random.uniform(0.6, 1.5)
        col = tuple(int(min(255, c * tone)) for c in (40, 84, 44))
        draw.line([(x, y), (x + math.cos(angle) * length, y + math.sin(angle) * length)], fill=col, width=1)
    color = np.array(canvas.filter(ImageFilter.GaussianBlur(0.3)), float)
    clumps = fft_noise(1.6, seed + 1) * 0.5 + 0.5
    return image(color * (0.75 + 0.45 * clumps)[..., None])


def leaves(seed=28):
    """листва: много мелких листьев внахлёст (светлые наверху гроздей, тёмные в глубине)."""
    random = rng(seed)
    canvas = Image.new('RGB', (SIZE, SIZE), (24, 44, 18))
    draw = ImageDraw.Draw(canvas)
    clusters = fft_noise(1.7, seed + 1) * 0.5 + 0.5
    for layer in range(3):
        for _ in range(5200):
            x, y = random.uniform(0, SIZE), random.uniform(0, SIZE)
            light = clusters[int(y) % SIZE, int(x) % SIZE]
            tone = (0.45 + 0.35 * layer) * (0.7 + 0.7 * light) * random.uniform(0.8, 1.2)
            col = (int(min(255, 70 * tone)), int(min(255, 118 * tone)), int(min(255, 44 * tone)))
            angle = random.uniform(0, np.pi)
            length, width = random.uniform(5, 9), random.uniform(2.5, 4)
            dx, dy = math.cos(angle) * length, math.sin(angle) * length
            for sx in (-SIZE, 0, SIZE):
                for sy in (-SIZE, 0, SIZE):
                    if -12 < x + sx < SIZE + 12 and -12 < y + sy < SIZE + 12:
                        draw.line([(x + sx - dx, y + sy - dy), (x + sx + dx, y + sy + dy)], fill=col, width=int(width))
    return canvas.filter(ImageFilter.GaussianBlur(0.5))


def moongate(seed=29):
    """лунные врата: вертикальный овал, бело-голубой в середине, синий к краю, вихрь
    (для сложения: чёрное прозрачно)."""
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    u = (xx - SIZE / 2) / (SIZE * 0.42)
    v = (yy - SIZE / 2) / (SIZE * 0.49)
    radius = np.hypot(u, v)
    angle = np.arctan2(v, u)
    swirl = np.sin(angle * 3 + radius * 9 + fft_noise(1.5, seed) * 2) * 0.5 + 0.5
    core = smooth(1.0, 0.0, radius)
    color = np.array([40, 90, 255])[None, None] * smooth(1.02, 0.7, radius)[..., None]
    color += np.array([140, 190, 255])[None, None] * (core ** 1.4 * (0.6 + 0.4 * swirl))[..., None]
    color += np.array([255, 255, 255])[None, None] * (core ** 6)[..., None] * 0.8
    edge = smooth(0.08, 0.0, np.abs(radius - 0.97))
    color += np.array([120, 170, 255]) * edge[..., None] * 0.8
    return image(color)


def glow_blue(seed=30):
    """мягкое пятно голубого света (сложением) - свечение пещеры"""
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    radius = np.hypot(xx - SIZE / 2, yy - SIZE / 2) / (SIZE / 2)
    value = smooth(1.0, 0.0, radius) ** 2
    return image(np.array([70, 120, 255])[None, None] * value[..., None])


def cave_dark(seed=31):
    """стены пещеры: тёмная скала"""
    color = np.array(cliff(seed, base=(70, 70, 76)), float)
    return image(color)


def iron(seed=32):
    noise = fft_noise(1.2, seed) * 0.5 + 0.5
    rust = smooth(0.55, 0.8, fft_noise(1.6, seed + 1) * 0.5 + 0.5)
    color = tint(noise, (50, 50, 52), (82, 82, 86))
    return image(mix(color, np.array([110, 66, 36]), rust * 0.5))


def rope(seed=33):
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] + 0.5
    twist = np.sin((xx + yy) * 0.25) * 0.5 + 0.5
    return image(np.array([150, 126, 84])[None, None] * (0.7 + 0.4 * twist)[..., None])


def hull(seed=34):
    """борт корабля: горизонтальные доски внакрой, тёмные, смолёные швы."""
    color = np.array(planks(seed, count=10, vertical=False, base=(110, 78, 50), weathered=0.1, nails=False), float)
    yy = (np.mgrid[0:SIZE, 0:SIZE][0] + 0.5) % (SIZE / 10) / (SIZE / 10)
    color *= (0.75 + 0.35 * smooth(0, 0.8, yy))[..., None]
    return image(color)


def textures():
    """все текстуры карты: имя -> изображение"""
    return {
        'hb_log': logs(1), 'hb_log_end': log_end(2), 'hb_bark': bark(3),
        'hb_plank': planks(4), 'hb_thatch': thatch(5), 'hb_shingle': shingles(6),
        'hb_tile': shingles(7, rows=9, base=(170, 82, 52), red=True),
        'hb_crate': crate(8), 'hb_barrel': barrel(9), 'hb_deck': deck(10), 'hb_hay': hay(11),
        'hb_logpile': log_pile(12), 'hb_stone': masonry(13), 'hb_cobble': cobble(14), 'hb_cliff': cliff(15),
        'hb_boulder': boulder(16), 'hb_timber': timber(18), 'hb_plaster': image(plaster(17)),
        'hb_grass': grass(19), 'hb_dirt': dirt(20), 'hb_sand': sand(21), 'hb_seabed': seabed(22),
        'hb_detail': detail(23), 'hb_water': water(24), 'hb_foam': water_foam(25), 'hb_sail': sail(26),
        'hb_needles': needles(27), 'hb_leaves': leaves(28), 'hb_moongate': moongate(29), 'hb_glow': glow_blue(30),
        'hb_cave': cave_dark(31), 'hb_iron': iron(32), 'hb_rope': rope(33), 'hb_hull': hull(34),
        'hb_plank_dark': planks(35, base=(92, 70, 52), weathered=0.1),
        'hb_logwood': logwood(36), 'hb_fieldstone': fieldstone(37), 'hb_stake': stake(38),
    }


def preview(images, path, columns=6, cell=256):
    names = sorted(images)
    rows = (len(names) + columns - 1) // columns
    sheet = Image.new('RGB', (columns * cell, rows * (cell + 16)), (30, 30, 30))
    draw = ImageDraw.Draw(sheet)
    for number, name in enumerate(names):
        x, y = number % columns * cell, number // columns * (cell + 16)
        picture = images[name].resize((cell, cell), Image.LANCZOS)
        if picture.mode == 'RGBA':
            back = Image.new('RGB', (cell, cell), (200, 200, 200))
            back.paste(picture, (0, 0), picture)
            picture = back
        sheet.paste(picture, (x, y + 16))
        draw.text((x + 4, y + 2), name, fill=(230, 230, 230))
    sheet.save(path)


if __name__ == '__main__':
    folder = sys.argv[1] if len(sys.argv) > 1 else '/tmp/harbor_textures'
    os.makedirs(folder, exist_ok=True)
    images = textures()
    images.update(foliage_textures())
    for name, picture in images.items():
        picture.save(os.path.join(folder, name + '.png'))
    preview(images, os.path.join(folder, 'preview.png'))
    print('textures:', len(images), '->', folder)
