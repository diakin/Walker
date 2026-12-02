"""
Окрестности «Стройки» (02.12.2026): что видно за забором.

С севера и востока - жилой район до горизонта: вдоль забора улица (асфальт с разметкой,
тротуары), припаркованные машины, деревья; за ней дворы с пятиэтажками и башнями в 18-25
этажей (фасады d, e, f - по фотографиям пользователя: белые с зелёными вставками и остеклёнными
лоджиями, светлые панели с тёмными пилонами и балконами, абрикосовые с зелёными рамами),
поперечные улицы к краю карты. Дальше - панорама на небе (make_sky): кварталы в несколько рядов,
чем дальше, тем бледнее в дымке, перед ними кроны деревьев.

С юга и запада - поле: грунтовая дорога вдоль забора (в цветовой карте, make_map_site.py),
рощицы, линия электропередачи, у края карты опушка леса; на панораме - поле, лес вдали и
город на горизонте (на юго-западе).

Всё за забором вне игры (невидимые стены у забора): без столкновений (surfaceparm nonsolid),
без игровых теней. Тени зданий и деревьев на земле запекает q3map: деревья и здания не помечены
q3map_nosunshadow (isl.BAKED_SUN_SHADOW).

Вызывается из make_map_site.py: textures() - до сохранения текстур, build() - в расстановке,
make_sky() - вместо общего неба (своё имя env/walker_site_sky и шейдер walker/site_sky: небо
карт общее по имени, а панорама только этой).
"""
import math

import numpy as np

import make_map_beacons as mb
import make_map_islands as isl
import make_props as props

Z0 = mb.BASE_Z
EYE = 70                        # высота глаз робота над землёй, для панорамы
FLOOR = 16                      # этаж 3,6 м
STREET = 1194                   # ось улицы вдоль забора (север и восток), от центра карты
ROAD_HALF = 32                  # полуширина проезжей части (14 м на четыре полосы)
WALK = 14                       # тротуар
INNER = 1290                    # начало дворов
OUTER = 1580                    # край застройки (оболочка неба - на 1600)
CROSS = (-800, 0, 800)          # поперечные улицы (по ходу стороны)
CROSS_HALF = 22
RESIDENTIAL = ('north', 'east')
FIELD = ('south', 'west')

# имена шейдеров окрестностей: без столкновений; карта освещения крупная
SHADERS = ('asphalt', 'road_line', 'road_dash_x', 'road_dash_y', 'pavement', 'facade_d', 'facade_e', 'facade_f')
MATERIALS = ('leaves', 'leaves_dark', 'bark', 'car_red', 'car_white', 'car_blue', 'car_grey', 'car_black', 'car_glass',
             'pole', 'wire')


# ================================================================ текстуры

def tex_facade(seed, style):
    """фасады жилых домов (текстура 512 = 128 единиц, 8 пролётов по 16 и 8 этажей по 16):
    d - белые стены, зелёные вертикальные вставки через три пролёта, остеклённые лоджии на всю
    высоту через пролёт; e - светлые панели, широкие окна, тёмные пилоны через два пролёта,
    светлые плиты балконов по низу этажей; f - абрикосовая стена, окна с зелёными рамами."""
    size = isl.TEX
    local_rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size].astype(float)
    walls = {'d': (236, 236, 230), 'e': (224, 216, 202), 'f': (226, 188, 146)}
    color = np.array(walls[style], dtype=float)[None, None, :] * (0.95 + 0.07 * isl.normalize(isl.fft_noise(size, 1.1, seed))[..., None])
    bay, floor = 64, 64
    column = (x // bay).astype(int)
    row = (y // floor).astype(int)
    in_x, in_y = x % bay, y % floor
    half_width = {'d': 16, 'e': 22, 'f': 14}[style]
    window = (np.abs(in_x - bay / 2) < half_width) & (in_y > floor - 6 - 16 - 32) & (in_y < floor - 6 - 16)
    if style == 'd':
        accent = (column % 4) == 3
        color[accent] = np.array([118, 176, 88]) * (0.92 + 0.1 * isl.normalize(isl.fft_noise(size, 1.3, seed + 1))[accent, None])
        loggia = (column % 4) == 1
        window = window | (loggia & (in_y > 4) & (in_y < floor - 4) & (np.abs(in_x - bay / 2) < 28))
    if style == 'e':
        pylon = (column % 3) == 2
        color[pylon] = [78, 72, 72]
        window = window & ~pylon
        slab = (in_y > floor - 8) & ~pylon
        color[slab] = [242, 238, 230]
    band = (in_y > floor - 6) & (in_y <= floor - (8 if style == 'e' else 0))
    color[band] *= 0.88
    tones = local_rng.uniform(0.75, 1.2, (size // floor, size // bay))
    kind = local_rng.random((size // floor, size // bay))
    sky = np.clip(1.0 - (in_y - 8) / 48.0, 0, 1)
    glass = np.stack([84 + 46 * sky, 106 + 52 * sky, 126 + 56 * sky], axis=-1) * tones[row, column][..., None]
    glass[kind[row, column] < 0.16] *= 0.45
    curtain = kind[row, column] > 0.88
    glass[curtain] = glass[curtain] * 0.45 + np.array([200, 182, 150]) * 0.55
    color[window] = glass[window]
    frame_color = {'d': (240, 240, 236), 'e': (60, 56, 56), 'f': (70, 132, 78)}[style]
    frame = window & ((np.abs(np.abs(in_x - bay / 2) - (half_width - 1)) < 1.5) | (np.abs(in_x - bay / 2) < 1.0))
    color[frame] = frame_color
    shadow = (np.abs(in_x - bay / 2) < half_width + 2) & (in_y > floor - 22) & (in_y < floor - 19)
    color[shadow] *= 0.74
    return isl.to_image(color)


def tex_asphalt(seed, lines=None):
    """асфальт: тёмный, зерно, светлые заплаты; lines - разметка: 'line' - сплошная белая,
    'x' / 'y' - прерывистая по оси (16 единиц штрих, 16 промежуток)"""
    size = isl.TEX
    local_rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size].astype(float)
    color = np.full((size, size, 3), 70.0) * (0.86 + 0.24 * isl.normalize(isl.fft_noise(size, 1.4, seed)))[..., None]
    grain = local_rng.random((size, size))
    color[grain > 0.96] *= 1.35
    color[grain < 0.04] *= 0.7
    patch = isl.normalize(isl.fft_noise(size, 2.2, seed + 1)) > 0.86
    color[patch] *= 0.85
    paint = np.array([226, 226, 218])
    worn = 0.75 + 0.25 * isl.normalize(isl.fft_noise(size, 1.0, seed + 2))
    if lines == 'line':
        color[:] = paint * worn[..., None]
    elif lines == 'x':
        dash = (x % 128) < 64
        color[dash] = paint * worn[dash, None]
    elif lines == 'y':
        dash = (y % 128) < 64
        color[dash] = paint * worn[dash, None]
    return isl.to_image(color)


def tex_pavement(seed):
    """тротуарная плитка 32 × 32 (8 единиц) со швами"""
    size = isl.TEX
    y, x = np.mgrid[0:size, 0:size].astype(float)
    local_rng = np.random.default_rng(seed)
    tiles = local_rng.uniform(0.88, 1.08, (size // 32 + 1, size // 32 + 1))
    color = np.array([150.0, 146.0, 138.0])[None, None, :] * tiles[(y // 32).astype(int), (x // 32).astype(int)][..., None]
    color *= (0.92 + 0.12 * isl.normalize(isl.fft_noise(size, 1.5, seed)))[..., None]
    joint = ((x % 32) < 1.5) | ((y % 32) < 1.5)
    color[joint] *= 0.6
    return isl.to_image(color)


def tex_leaves(seed, dark=False):
    """крона: пятна листвы двух оттенков, просветы"""
    size = isl.TEX
    base = np.array([62.0, 96.0, 44.0]) if not dark else np.array([44.0, 70.0, 38.0])
    light = np.array([112.0, 150.0, 66.0]) if not dark else np.array([78.0, 110.0, 54.0])
    blotch = isl.normalize(isl.fft_noise(size, 0.9, seed))
    fine = isl.normalize(isl.fft_noise(size, 0.4, seed + 1))
    weight = np.clip(blotch * 0.7 + fine * 0.5 - 0.2, 0, 1)
    color = base[None, None, :] * (1 - weight[..., None]) + light[None, None, :] * weight[..., None]
    color[fine < 0.12] *= 0.55
    return isl.to_image(color)


def tex_flat(seed, rgb, noise=0.08):
    size = isl.TEX
    color = np.array(rgb, dtype=float)[None, None, :] * (1 - noise + 2 * noise * isl.normalize(isl.fft_noise(size, 1.2, seed)))[..., None]
    return isl.to_image(color)


def tex_bark(seed):
    size = isl.TEX
    y, x = np.mgrid[0:size, 0:size].astype(float)
    streaks = isl.normalize(isl.fft_noise(size, 1.0, seed))
    color = np.array([82.0, 70.0, 58.0])[None, None, :] * (0.7 + 0.5 * streaks[..., None])
    return isl.to_image(color)


def textures():
    """текстуры окрестностей: имя -> картинка (make_map_site.py кладёт их в SITE_TEXTURES)"""
    return {
        'facade_d': tex_facade(341, 'd'),
        'facade_e': tex_facade(342, 'e'),
        'facade_f': tex_facade(343, 'f'),
        'asphalt': tex_asphalt(344),
        'road_line': tex_asphalt(345, 'line'),
        'road_dash_x': tex_asphalt(346, 'x'),
        'road_dash_y': tex_asphalt(347, 'y'),
        'pavement': tex_pavement(348),
        'leaves': tex_leaves(349),
        'leaves_dark': tex_leaves(350, True),
        'bark': tex_bark(351),
        'car_red': tex_flat(352, (150, 34, 30)),
        'car_white': tex_flat(353, (214, 214, 210), 0.04),
        'car_blue': tex_flat(354, (40, 66, 120)),
        'car_grey': tex_flat(355, (120, 124, 128), 0.05),
        'car_black': tex_flat(356, (34, 36, 40), 0.05),
        'car_glass': tex_flat(357, (40, 52, 62), 0.1),
        'pole': tex_flat(358, (120, 120, 116), 0.1),
        'wire': tex_flat(359, (40, 40, 40), 0.02),
    }


# ================================================================ геометрия

def side_frame(side):
    """перевод координат стороны (по ходу u, наружу v) в карту"""
    if side == 'north':
        return lambda u, v: (u, v)
    if side == 'south':
        return lambda u, v: (-u, -v)
    if side == 'east':
        return lambda u, v: (v, -u)
    return lambda u, v: (-v, u)


def flat_box(to_map, u0, v0, u1, v1, z0, z1, side_shader, top=None, bottom='ao_side'):
    x0, y0 = to_map(u0, v0)
    x1, y1 = to_map(u1, v1)
    isl.add_box(min(x0, x1), min(y0, y1), z0, max(x0, x1), max(y0, y1), z1, side_shader, top, bottom)


def along_x(side):
    return side in ('north', 'south')


def streets(side, to_map, height):
    """улица вдоль забора: тротуары, проезжая часть, сплошные края и прерывистая ось; поперечные
    улицы к краю карты. height - верх асфальта (стороны чуть разные: на углу нет общей плоскости)"""
    dash = 'road_dash_x' if along_x(side) else 'road_dash_y'
    cross_dash = 'road_dash_y' if along_x(side) else 'road_dash_x'
    start, end = -1600, 1600
    flat_box(to_map, start, STREET - ROAD_HALF - WALK, end, STREET - ROAD_HALF, Z0 - 4, height + 1.5, 'pavement')
    flat_box(to_map, start, STREET + ROAD_HALF, end, STREET + ROAD_HALF + WALK, Z0 - 4, height + 1.5, 'pavement')
    flat_box(to_map, start, STREET - ROAD_HALF, end, STREET + ROAD_HALF, Z0 - 4, height, 'asphalt')
    for offset in (-ROAD_HALF + 3, ROAD_HALF - 4):
        flat_box(to_map, start, STREET + offset, end, STREET + offset + 1, height, height + 0.25, 'road_line', bottom='ao_side')
    # шириной 2: x и y брашей округляются до целых (isl.add_prism), полоса в 1 по оси 1194 выродилась
    flat_box(to_map, start, STREET - 1, end, STREET + 1, height, height + 0.25, dash, bottom='ao_side')
    for center in CROSS:
        flat_box(to_map, center - CROSS_HALF, STREET + ROAD_HALF + WALK, center + CROSS_HALF, OUTER + 20, Z0 - 4, height, 'asphalt')
        flat_box(to_map, center - 1, STREET + ROAD_HALF + WALK, center + 1, OUTER + 20, height, height + 0.25, cross_dash,
                 bottom='ao_side')


TREES = True                    # make_map_site выключает деревья и дома (02.12.2026)
BUILDINGS = True


def building(to_map, u0, v0, u1, v1, floors, style):
    """дом: коробка с фасадом (окна в этажах от z = 0: размеры кратны 16), кровля, парапет,
    на башне - машинное помещение"""
    if not BUILDINGS:
        return
    top = floors * FLOOR
    flat_box(to_map, u0, v0, u1, v1, -16, top, f'facade_{style}', 'tower_wall')
    flat_box(to_map, u0, v0, u1, v1, top, top + 3, 'tower_roof', 'tower_wall')
    if floors > 9:
        center_u, center_v = (u0 + u1) / 2, (v0 + v1) / 2
        flat_box(to_map, center_u - 12, center_v - 8, center_u + 12, center_v + 8, top + 3, top + 16, 'tower_roof', 'tower_wall')


def tree(mesh, x, y, height, radius, local_rng, dark=False, single=False):
    """дерево: ствол и одна-две кроны (икосаэдр из 80 треугольников, неровный)"""
    if not TREES:
        return
    props.cylinder(mesh, 'bark', (x, y, Z0 - 2), (x, y, Z0 + height * 0.45), max(1.2, radius * 0.12), 4, caps=False)
    blobs = 1 if single or local_rng.random() < 0.6 else 2
    sphere_points, sphere_faces = props.icosphere(1)
    for blob in range(blobs):
        center = np.array([x + local_rng.uniform(-0.3, 0.3) * radius, y + local_rng.uniform(-0.3, 0.3) * radius,
                           Z0 + height * (0.68 - 0.12 * blob)])
        size = radius * (1.0 - 0.25 * blob)
        stretch = np.array([size, size, size * local_rng.uniform(0.85, 1.25)])
        jitter = 1 + 0.18 * props.fbm(sphere_points * 3 + local_rng.uniform(0, 50, 3), 2)[:, None]
        points = center + sphere_points * stretch * jitter
        normals = props.vertex_normals(points, sphere_faces)
        mesh.add('leaves_dark' if dark else 'leaves', points, normals, sphere_faces)


def car(mesh, x, y, heading, local_rng):
    """легковая машина: кузов, кабина со стёклами (4,5 × 1,8 м)"""
    paint = str(local_rng.choice(['car_red', 'car_white', 'car_white', 'car_blue', 'car_grey', 'car_grey', 'car_black']))
    axis_x = np.array([math.cos(heading), math.sin(heading), 0.0])
    axis_y = np.array([-math.sin(heading), math.cos(heading), 0.0])
    axis_z = np.array([0.0, 0.0, 1.0])
    base = np.array([x, y, Z0])
    props.oriented_box(mesh, paint, base + axis_z * 3.2, axis_x, axis_y, axis_z, (10, 4, 2.2))
    props.oriented_box(mesh, 'car_glass', base + axis_z * 6.4 - axis_x * 1.0, axis_x, axis_y, axis_z, (5.5, 3.6, 1.2))
    props.oriented_box(mesh, paint, base + axis_z * 7.8 - axis_x * 1.0, axis_x, axis_y, axis_z, (5.2, 3.5, 0.3))
    props.oriented_box(mesh, 'car_black', base + axis_z * 0.9, axis_x, axis_y, axis_z, (8.6, 3.8, 0.9))  # колёса


def residential(side, seed):
    """жилая сторона: улица, деревья вдоль неё, машины у тротуара, кварталы между поперечными
    улицами: пятиэтажка вдоль улицы и одна-две башни за ней, деревья во дворах"""
    local_rng = np.random.default_rng(seed)
    to_map = side_frame(side)
    streets(side, to_map, Z0 + (0.6 if side == 'north' else 0.9))
    segments = []
    edges = [-1600] + [value for center in CROSS for value in (center - CROSS_HALF, center + CROSS_HALF)] + [1600]
    for index in range(0, len(edges), 2):
        segments.append((edges[index] + 16, edges[index + 1] - 16))
    trees_mesh = props.Mesh()
    cars_mesh = props.Mesh()
    for u0, u1 in segments:
        # угол с улицей другой стороны: её коридор свободен
        if side == 'north':
            u1 = min(u1, STREET - ROAD_HALF - WALK - 30) if u1 > STREET - 100 else u1
        if side == 'east':
            u0 = max(u0, -(STREET - ROAD_HALF - WALK - 30)) if u0 < -(STREET - 100) else u0
        if u1 - u0 < 120:
            continue
        # пятиэтажка вдоль улицы (кратно 16), с разрывом-проездом посередине у длинных
        length = (u1 - u0 - 32) // 16 * 16
        start = u0 + 16
        v0 = INNER
        depth = 48
        floors = 5 if local_rng.random() < 0.7 else 9
        if length > 480:
            first = (length // 2 - 24) // 16 * 16
            building(to_map, start, v0, start + first, v0 + depth, floors, 'e')
            building(to_map, start + first + 48, v0, start + length, v0 + depth, floors, 'e')
        else:
            building(to_map, start, v0, start + length, v0 + depth, floors, 'e')
        # башни за ней
        count = 1 if u1 - u0 < 500 else 2
        for tower in range(count):
            width = int(local_rng.choice([80, 96, 112, 128]))
            tower_depth = int(local_rng.choice([64, 80]))
            slot = (u1 - u0) / count
            center = u0 + slot * (tower + 0.5) + local_rng.uniform(-0.15, 0.15) * slot
            center = round(center / 16) * 16
            back = int(local_rng.choice([1440, 1456, 1472]))
            floors = int(local_rng.integers(18, 26))
            building(to_map, center - width / 2, back, center + width / 2, back + tower_depth, floors,
                     str(local_rng.choice(['d', 'd', 'f'])))
        # деревья во дворе
        for _ in range(int((u1 - u0) / 90)):
            u = local_rng.uniform(u0 + 20, u1 - 20)
            v = local_rng.uniform(INNER + depth + 24, 1420)
            x, y = to_map(u, v)
            tree(trees_mesh, x, y, local_rng.uniform(40, 62), local_rng.uniform(13, 19), local_rng)
    # деревья вдоль улицы (за тротуаром) и машины у обочины
    for u in np.arange(-1560, 1560, 72):
        if any(abs(u - center) < CROSS_HALF + 20 for center in CROSS):
            continue
        x, y = to_map(u + local_rng.uniform(-10, 10), STREET + ROAD_HALF + WALK + 14)
        if max(abs(x), abs(y)) > 1585:
            continue
        tree(trees_mesh, x, y, local_rng.uniform(44, 60), local_rng.uniform(12, 16), local_rng)
    heading = 0.0 if along_x(side) else math.pi / 2
    for lane in (-1, 1):
        u = -1560.0
        while u < 1560:
            u += local_rng.uniform(22, 60)
            if local_rng.random() < 0.45 or any(abs(u - center) < CROSS_HALF + 14 for center in CROSS):
                continue
            x, y = to_map(u, STREET + lane * (ROAD_HALF - 8))
            if max(abs(x), abs(y)) > 1580:
                continue
            car(cars_mesh, x, y, heading + (0 if lane > 0 else math.pi) + local_rng.uniform(-0.04, 0.04), local_rng)
    add_chunked(f'trees_{side}', trees_mesh)
    add_chunked(f'cars_{side}', cars_mesh)


def add_chunked(name, mesh):
    """модель больше 1000 единиц не помещается в MD3: делит по треугольникам на куски по
    квадратам 900 × 900"""
    if not mesh.parts:
        return
    chunks = {}
    for material, (positions, normals, faces, _) in mesh.parts.items():
        if not positions:
            continue
        positions, normals, faces = np.concatenate(positions), np.concatenate(normals), np.concatenate(faces)
        centers = positions[faces].mean(axis=1)
        keys = np.floor((centers[:, :2] + 2000) / 900).astype(int)
        for key in {tuple(value) for value in keys}:
            chosen = faces[(keys[:, 0] == key[0]) & (keys[:, 1] == key[1])]
            used, remap = np.unique(chosen, return_inverse=True)
            part = chunks.setdefault(key, props.Mesh())
            part.add(material, positions[used], normals[used], remap.reshape(-1, 3))
    for index, key in enumerate(sorted(chunks)):
        props.add_prop(f'{name}_{index}', chunks[key])


def field(side, seed):
    """полевая сторона: рощицы, опушка леса у края карты; на юге - линия электропередачи"""
    local_rng = np.random.default_rng(seed)
    to_map = side_frame(side)
    trees_mesh = props.Mesh()
    for _ in range(9):
        center_u, center_v = local_rng.uniform(-1450, 1450), local_rng.uniform(1300, 1480)
        for _ in range(int(local_rng.integers(3, 7))):
            x, y = to_map(center_u + local_rng.normal(0, 26), center_v + local_rng.normal(0, 18))
            tree(trees_mesh, x, y, local_rng.uniform(42, 70), local_rng.uniform(13, 20), local_rng, local_rng.random() < 0.5)
    for u in np.arange(-1580, 1580, 42):
        v = 1560 + local_rng.uniform(-14, 14)
        x, y = to_map(u + local_rng.uniform(-12, 12), v)
        if max(abs(x), abs(y)) > 1590:
            continue
        tree(trees_mesh, x, y, local_rng.uniform(60, 90), local_rng.uniform(17, 24), local_rng, True, single=True)
    add_chunked(f'forest_{side}', trees_mesh)
    if side == 'south':
        poles = props.Mesh()
        tops = []
        for u in np.arange(-1500, 1501, 375):
            x, y = to_map(u, 1390)
            props.lattice_mast(poles, (x, y), Z0 - 2, Z0 + 150, 7, 2, 'pole')
            props.beam(poles, 'pole', (x - 26, y, Z0 + 140), (x + 26, y, Z0 + 140), 2.5)
            tops.append((x, y))
        for (first_x, first_y), (second_x, second_y) in zip(tops, tops[1:]):
            for offset in (-24, 0, 24):
                start = np.array([first_x + offset, first_y, Z0 + 136])
                end = np.array([second_x + offset, second_y, Z0 + 136])
                points = [start + (end - start) * step / 8 - np.array([0, 0, 18 * math.sin(math.pi * step / 8)]) for step in range(9)]
                for point, following in zip(points, points[1:]):
                    props.beam(poles, 'wire', point, following, 0.5)
        add_chunked('powerline', poles)


def build():
    """окрестности за забором; шейдеры без столкновений, тени зданий и деревьев запекает q3map"""
    paused = props._caster_pause[0]
    props._caster_pause[0] += 1             # без игровых теней: вне поля
    for index, side in enumerate(RESIDENTIAL):
        residential(side, 2400 + index)
    for index, side in enumerate(FIELD):
        field(side, 2500 + index)
    props._caster_pause[0] = paused


# ================================================================ панорама на небе

SKY_NAME = 'env/walker_site_sky'
HORIZON = np.array([186.0, 196.0, 194.0])


def residential_weight(azimuth):
    """доля жилого района по азимуту (градусы, 0 - восток, 90 - север): восток и север"""
    angle = (azimuth + 360) % 360
    centered = (angle - 45 + 180) % 360 - 180            # 0 - северо-восток
    return np.clip((100 - np.abs(centered)) / 20, 0, 1)


def city_weight(azimuth):
    """город на горизонте над полем: юго-запад"""
    angle = (azimuth + 360) % 360
    return np.clip((22 - np.abs(angle - 222)) / 8, 0, 1)


def panorama_layers(bins):
    """ряды домов по азимуту: для каждого ряда - верх (рад), номер дома, место на фасаде
    (единицы) и цвета. Ряд дальше - ниже и бледнее"""
    local_rng = np.random.default_rng(77)
    palettes = [((236, 236, 230), (118, 176, 88)), ((224, 216, 202), (78, 72, 72)), ((226, 188, 146), (70, 132, 78)),
                ((206, 210, 214), (96, 120, 150)), ((230, 222, 200), (180, 120, 70)), ((214, 200, 186), (150, 150, 146))]
    azimuths = (np.arange(bins) + 0.5) / bins * 360.0
    layers = []
    for distance, kind in ((12000, 'city'), (11000, 'res'), (7600, 'res'), (5200, 'res'), (3600, 'res'), (2600, 'res')):
        top = np.full(bins, -10.0)
        facade = np.zeros(bins)
        wall = np.zeros((bins, 3))
        accent = np.zeros((bins, 3))
        accent_step = np.zeros(bins, dtype=int)
        position = 0.0
        while position < 360.0:
            width_units = local_rng.uniform(60, 240) if kind == 'res' else local_rng.uniform(60, 160)
            gap_units = local_rng.uniform(10, 120) if kind == 'res' else local_rng.uniform(10, 140)
            span = math.degrees(width_units / distance)
            gap = math.degrees(gap_units / distance)
            weight = residential_weight(np.array([position]))[0] if kind == 'res' else city_weight(np.array([position]))[0]
            if local_rng.random() < weight:
                if kind == 'res':
                    floors = local_rng.choice([5, 9, 12, 17, 20, 24, 27]) * (1.0 if distance > 3000 else 0.8)
                else:
                    floors = local_rng.uniform(20, 48)
                height = floors * FLOOR
                first = int(position / 360 * bins)
                last = min(bins, int((position + span) / 360 * bins) + 1)
                elevation = math.atan2(height - EYE, distance)
                closer = top[first:last] < elevation
                indices = np.arange(first, last)[closer]
                top[indices] = elevation
                facade[indices] = (azimuths[indices] - position) / 360 * 2 * math.pi * distance
                wall_color, accent_color = palettes[local_rng.integers(len(palettes))]
                shade = local_rng.uniform(0.86, 1.06)
                wall[indices] = np.array(wall_color) * shade
                accent[indices] = np.array(accent_color) * shade
                accent_step[indices] = local_rng.choice([3, 4, 5, 0])
            position += span + gap
        layers.append((distance, top, facade, wall, accent, accent_step))
    return layers


def site_sky_color(direction, layers, bins):
    color = isl.sky_color(direction).astype(float)
    azimuth = np.degrees(np.arctan2(direction[..., 1], direction[..., 0]))
    elevation = np.arcsin(np.clip(direction[..., 2], -1, 1))
    bin_index = (((azimuth + 360) % 360) / 360 * bins).astype(int) % bins
    resident = residential_weight(azimuth)
    sun_azimuth = isl.SUN_AZIMUTH
    facing = np.cos(np.radians(azimuth + 180 - sun_azimuth))
    light = 0.72 + 0.32 * np.clip(facing, 0, 1)
    # земля ниже горизонта - план с высоты глаз: в жилом секторе кварталы (улицы, крыши, дворы,
    # кроны), над полем - лоскуты полей с лесополосами; дальше рисунок сливается в средний цвет
    # (иначе мельтешит) и уходит в дымку
    below = elevation < 0
    distance = EYE / np.maximum(np.tan(-elevation), 1e-4)
    distance = np.minimum(distance, 60000)
    haze = 1 - np.exp(-distance / 6500)
    ground_x = distance * np.cos(np.radians(azimuth))
    ground_y = distance * np.sin(np.radians(azimuth))

    def cell_hash(cell_x, cell_y, salt):
        return (np.sin(cell_x * 127.1 + cell_y * 311.7 + salt * 74.7) * 43758.5453) % 1.0

    block = 360.0
    block_x, block_y = np.floor(ground_x / block), np.floor(ground_y / block)
    local_u, local_v = ground_x - block_x * block, ground_y - block_y * block
    swap = cell_hash(block_x, block_y, 1) > 0.5
    along_u = np.where(swap, local_v, local_u)
    along_v = np.where(swap, local_u, local_v)
    road = (local_u < 36) | (local_v < 36)
    slab = (along_u > 70) & (along_u < 320) & (((along_v > 70) & (along_v < 122)) | ((along_v > 230) & (along_v < 282)))
    tower = (cell_hash(block_x, block_y, 2) > 0.4) & (np.abs(along_u - 200) < 40) & (np.abs(along_v - 176) < 30)
    crown_x, crown_y = np.floor(ground_x / 18), np.floor(ground_y / 18)
    crown_center = np.hypot(ground_x - (crown_x + 0.5) * 18, ground_y - (crown_y + 0.5) * 18)
    crown = (cell_hash(crown_x, crown_y, 3) > 0.62) & (crown_center < 5 + 4 * cell_hash(crown_x, crown_y, 7))
    roof_shade = 0.85 + 0.25 * cell_hash(block_x, block_y, 4)
    town = np.zeros(direction.shape)
    town[:] = [92, 118, 70]
    town[crown] = [58, 84, 46]
    town[slab | tower] = (np.array([132, 132, 128]) * roof_shade[..., None])[slab | tower]
    town[road] = [88, 90, 92]
    town_mean = np.array([104, 114, 92])
    field_size = 700.0
    field_x, field_y = np.floor(ground_x / field_size), np.floor(ground_y / field_size)
    crops = np.array([[126, 142, 70], [150, 150, 84], [108, 128, 62], [170, 156, 96], [96, 112, 60], [138, 132, 80]])
    pick = (cell_hash(field_x, field_y, 5) * len(crops)).astype(int) % len(crops)
    fields = crops[pick].astype(float)
    edge_u, edge_v = ground_x - field_x * field_size, ground_y - field_y * field_size
    hedge = ((edge_u < 22) | (edge_v < 22)) & (cell_hash(field_x, field_y, 6) > 0.35)
    fields[hedge] = [52, 76, 42]
    fields_mean = np.array([126, 136, 74])
    blur = np.clip((distance - 2500) / 5000, 0, 1)[..., None]
    town = town * (1 - blur) + town_mean * blur
    fields = fields * (1 - blur) + fields_mean * blur
    # 0,8: в тон освещённой траве рельефа у края карты (иначе на стыке светлая полоса)
    ground = (fields * (1 - resident[..., None]) + town * resident[..., None]) * 0.8
    ground = ground * (1 - haze[..., None]) + HORIZON * haze[..., None]
    color[below] = ground[below]
    def draw_houses(selected):
        for distance, top, facade, wall, accent, accent_step in selected:
            base = -math.atan2(EYE, distance)
            inside = (elevation <= top[bin_index]) & (elevation >= base)
            if not inside.any():
                continue
            height_units = np.tan(elevation) * distance + EYE
            floor_row = height_units / FLOOR
            in_floor = floor_row % 1.0
            along = facade[bin_index]
            in_bay = (along / FLOOR) % 1.0
            bay = (along // FLOOR).astype(int)
            steps = accent_step[bin_index]
            pixel = wall[bin_index].copy()
            accent_pixel = accent[bin_index]
            use_accent = (steps > 0) & ((bay % np.maximum(steps, 1)) == 0)
            pixel[use_accent] = accent_pixel[use_accent]
            window = (in_floor > 0.32) & (in_floor < 0.78) & (in_bay > 0.18) & (in_bay < 0.82)
            tone = 0.75 + 0.5 * ((np.sin(bay * 12.9898 + np.floor(floor_row) * 78.233) * 43758.5453) % 1.0)
            glass = np.stack([90 * tone, 112 * tone, 134 * tone], axis=-1)
            pixel[window] = glass[window]
            pixel = pixel * light[..., None]
            # кромка крыши темнее, низ домов в тени деревьев и соседей
            roof = elevation > top[bin_index] - 0.0006
            pixel[roof] *= 0.8
            fog = 1 - math.exp(-min(distance, 8000) / 6500)       # город на горизонте виден чётче
            pixel = pixel * (1 - fog) + HORIZON * fog
            color[inside] = pixel[inside]
            # кроны деревьев перед ближними рядами
            if distance <= 5200:
                local_rng = np.random.default_rng(int(distance))
                crowns = np.abs(np.sin(np.arange(bins) * 0.55 + local_rng.random())) * 0.6 + local_rng.random(bins) * 0.4
                crown_top = np.arctan2(28 + 26 * crowns - EYE, distance - 300)
                in_crown = (elevation <= crown_top[bin_index]) & (elevation >= base) & (resident > 0.5)
                leaf = np.array([54, 82, 44]) * light[..., None]
                leaf = leaf * (1 - fog) + HORIZON * fog
                color[in_crown] = leaf[in_crown]

    # город на горизонте - за лесом, кварталы жилого района - перед ним
    draw_houses([layer for layer in layers if layer[0] >= 12000])
    # лес над полем: два ряда (ближний тёмный, дальний в дымке)
    for forest_distance, seed, tall in ((7000, 81, 150), (3000, 82, 125)):
        local_rng = np.random.default_rng(seed)
        profile = np.cumsum(local_rng.normal(0, 1, bins))
        profile = profile - np.convolve(profile, np.ones(301) / 301, mode='same')
        crowns = np.abs(np.sin(np.arange(bins) * 0.9 + local_rng.random()))
        height = tall * (0.75 + 0.06 * profile / (np.std(profile) + 1e-6) + 0.2 * crowns)
        top = np.arctan2(height - EYE, forest_distance)
        base = -math.atan2(EYE, forest_distance)
        field_side = 1 - resident
        inside = (elevation <= top[bin_index]) & (elevation >= base) & (field_side > 0.5)
        mottle = isl.normalize(np.sin(azimuth * 40 + elevation * 900) + np.sin(azimuth * 17 - elevation * 400))
        leaf = np.array([40, 62, 36]) * (0.8 + 0.4 * mottle)[..., None]
        fog = 1 - math.exp(-forest_distance / 6500)
        leaf = leaf * light[..., None] * (1 - fog) + HORIZON * fog
        color[inside] = leaf[inside]
    draw_houses([layer for layer in layers if layer[0] < 12000])
    return np.clip(color, 0, 255)


def make_sky():
    """панорама: шесть граней куба (как isl.make_sky), стороны 1024 - мелкие дома на горизонте"""
    from PIL import Image
    bins = 16384
    layers = panorama_layers(bins)
    axis_map = [(3, -1, 2), (-3, 1, 2), (1, 3, 2), (-1, -3, 2), (-2, -1, 3), (2, -1, -3)]
    texorder = [0, 2, 1, 3, 4, 5]
    suffix = ['rt', 'bk', 'lf', 'ft', 'up', 'dn']
    for axis, mapping in enumerate(axis_map):
        size = 1024 if axis < 4 else 256
        v_index, u_index = np.mgrid[0:size, 0:size] + 0.5
        s_coord = u_index / size * 2 - 1
        t_coord = 1 - v_index / size * 2
        base = np.stack([s_coord, t_coord, np.ones_like(s_coord)], axis=-1)
        direction = np.zeros_like(base)
        for component, source in enumerate(mapping):
            value = base[..., abs(source) - 1]
            direction[..., component] = value if source > 0 else -value
        direction /= np.linalg.norm(direction, axis=-1, keepdims=True)
        image = Image.fromarray(site_sky_color(direction, layers, bins).astype(np.uint8))
        isl.save_texture(f'{SKY_NAME}_{suffix[texorder[axis]]}', image, quality=88)


def sky_shader():
    return f"""textures/walker/site_sky
{{
	qer_editorimage {SKY_NAME}_up.tga
	surfaceparm sky
	surfaceparm noimpact
	surfaceparm nolightmap
	surfaceparm nomarks
	q3map_sun 1 0.95 0.86 240 {isl.SUN_AZIMUTH:g} {isl.SUN_ELEVATION:g}
	q3map_surfacelight 0
	skyparms {SKY_NAME} - -
}}
"""
