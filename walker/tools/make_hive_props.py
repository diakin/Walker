"""Органические постройки и текстуры карты «Улей» (wk_hive), 05.12.2026.

В духе зергов StarCraft, но свои: бугристые ульи из хитина и плоти, изогнутые шипы, споровые
башни, рёбра огромного скелета, кладки светящихся яиц. Формы — протяжки сечений вдоль кривых
(make_spires_props: loft, sweep, ellipsoid_cap): поверхности гладкие, острые только кончики шипов.

  hive    улей: купол из долей с бороздами, хитиновые рёбра, светящиеся устья, щупальца у основания
  spore   споровая башня: изогнутый стебель с кольцами, луковица со светящимися пятнами
  spines  гряда изогнутых шипов на бугре плоти (укрытие)
  ribs    два огромных изогнутых бивня аркой над проходом
  eggs    кладка яиц (светятся изнутри)

Материалы: zg_carapace (хитин), zg_flesh (плоть), zg_bone (кость) — освещаются, у хитина
отблеск; zg_glow (жёлто-зелёное свечение), zg_egg — светятся сами.
"""
import math
import numpy as np
from PIL import Image
from scipy import ndimage

import make_props as props
import make_spires_props as sp

CARAPACE, FLESH, BONE, GLOW, EGG = 'zg_carapace', 'zg_flesh', 'zg_bone', 'zg_glow', 'zg_egg'
props.TILE.update({CARAPACE: 160, FLESH: 128, BONE: 128, GLOW: 48, EGG: 48})
EMISSIVE = {GLOW, EGG}
LIGHTS = []                 # (x, y, z, яркость, цвет)
GLOW_COLOR = (0.75, 1.0, 0.35)


def _circle_section(count, radius):
    angles = np.linspace(0, 2 * math.pi, count, endpoint=False)
    return np.stack([np.cos(angles) * radius, np.sin(angles) * radius], axis=1)


def horn(mesh, material, base, direction, length, radius, bend, side, count=10, sides=10, tip=0.04, cast=True):
    """изогнутый рог: от base по direction, загибается в сторону side на bend (доля длины),
    сечение круглое, к концу сужается до tip радиуса."""
    base = np.asarray(base, dtype=float)
    direction = np.asarray(direction, dtype=float); direction /= np.linalg.norm(direction)
    side = np.asarray(side, dtype=float); side /= np.linalg.norm(side)
    path = []
    for index in range(count):
        t = index / (count - 1)
        path.append(base + direction * length * t + side * length * bend * t * t)
    path = np.array(path)
    sections = [_circle_section(sides, radius * (1 - (1 - tip) * (index / (count - 1)) ** 1.3)) for index in range(count)]
    hint = np.cross(direction, side)
    if np.linalg.norm(hint) < 1e-6:
        hint = np.array([1.0, 0, 0])
    rings = sp.sweep(mesh, material, path, sections, hint, cap_start=True, cap_end=True)
    if cast:
        props.caster(rings[: count // 2 + 1].reshape(-1, 3))
        props.caster(rings[count // 2:].reshape(-1, 3))
    return path


def blob(mesh, material, center, radii, turn=0.0, detail=True, full=True, bumps=0.08, seed=1):
    """бугристый эллипсоид (плоть, луковицы)."""
    local = np.random.default_rng(seed)
    angle = math.radians(turn)
    axes = (np.array([math.cos(angle), math.sin(angle), 0.0]), np.array([-math.sin(angle), math.cos(angle), 0.0]),
            np.array([0, 0, 1.0]))
    rings = sp.ellipsoid_cap(mesh, material, center, axes, radii, detail, full)
    if bumps:
        # бугры: смещение вершин последнего добавленного куска по нормали
        positions = mesh.parts[material][0][-1]
        normals = mesh.parts[material][1][-1]
        phase = local.uniform(0, 6.28, 3)
        wave = (np.sin(positions[:, 0] * 0.05 + phase[0]) * np.sin(positions[:, 1] * 0.06 + phase[1]) *
                np.sin(positions[:, 2] * 0.07 + phase[2]))
        positions += normals * (wave * bumps * min(radii))[:, None]
    return rings


def glow_spot(mesh, center, outward, size):
    """светящееся устье: сплющенный эллипсоид по нормали поверхности."""
    outward = np.asarray(outward, dtype=float); outward /= np.linalg.norm(outward)
    axis_a, axis_b = sp.orthonormal(outward)
    sp.ellipsoid_cap(mesh, GLOW, center, (axis_a, axis_b, outward), (size, size * 0.7, size * 0.35), True, False)


# ================================================================ постройки

def hive(x, y, base_z, radius, height, turn, detail=True):
    """улей: купол из пяти долей с бороздами, хитиновые рёбра по бороздам, устья, щупальца."""
    mesh = props.Mesh()
    local = np.random.default_rng(int(x * 3 + y * 7) % 100000)
    lobes = 5
    turn_rad = math.radians(turn)
    count = 40 if detail else 20
    levels = 14 if detail else 8
    profile = [(0.92, 0.0), (1.0, 0.12), (0.98, 0.3), (0.86, 0.5), (0.66, 0.68), (0.42, 0.82), (0.2, 0.93), (0.02, 1.0)]
    profile = np.array(profile)
    zs = np.linspace(0, 1, levels)
    radius_at = np.interp(zs, profile[:, 1], profile[:, 0])
    angles = np.linspace(0, 2 * math.pi, count, endpoint=False) + turn_rad
    rings = []
    for level, z in enumerate(zs):
        lobe = 1 + 0.13 * np.cos(lobes * (angles - turn_rad) + z * 1.2) * (1 - z * 0.6)
        bump = 1 + 0.04 * np.sin(angles * 3 + z * 7 + local.uniform(0, 6))
        r = radius * radius_at[level] * lobe * bump
        rings.append(np.column_stack([x + np.cos(angles) * r, y + np.sin(angles) * r, np.full(count, base_z - 8 + (height + 8) * z)]))
    rings = np.array(rings)
    bands = [FLESH if level == 0 else CARAPACE for level in range(levels - 1)]
    sp.loft(mesh, CARAPACE, rings, True, False, True, bands)
    props.caster(rings[: levels // 2 + 1].reshape(-1, 3))
    props.caster(rings[levels // 2:].reshape(-1, 3))
    # рёбра по бороздам между долями
    for lobe_index in range(lobes):
        angle = turn_rad + (lobe_index + 0.5) * 2 * math.pi / lobes
        outward = np.array([math.cos(angle), math.sin(angle)])
        path = []
        for z in np.linspace(0.02, 0.88, 9):
            r = radius * np.interp(z, profile[:, 1], profile[:, 0]) * (1 - 0.13 * (1 - z * 0.6)) + 10
            path.append((x + outward[0] * r, y + outward[1] * r, base_z + height * z))
        path = np.array(path)
        sections = [sp.lens_section(8 if detail else 6, 30 * (1 - 0.6 * t), 18 * (1 - 0.5 * t)) for t in np.linspace(0, 1, len(path))]
        sp.sweep(mesh, BONE if lobe_index % 2 else CARAPACE, path, sections, (-outward[1], outward[0], 0), True, True)
    # устья
    for lobe_index in range(lobes):
        angle = turn_rad + lobe_index * 2 * math.pi / lobes
        z = 0.32 + 0.08 * (lobe_index % 2)
        r = radius * np.interp(z, profile[:, 1], profile[:, 0]) * 1.13 * (1 - 0.08)
        center = (x + math.cos(angle) * r, y + math.sin(angle) * r, base_z + height * z)
        glow_spot(mesh, center, (math.cos(angle), math.sin(angle), 0.3), radius * 0.13)
        if lobe_index % 2 == 0:
            LIGHTS.append((x + math.cos(angle) * (r + 40), y + math.sin(angle) * (r + 40), base_z + height * z, 160, GLOW_COLOR))
    # шипы на макушке
    for index in range(4 if detail else 2):
        angle = turn_rad + index * math.pi / 2 + 0.4
        start = np.array([x + math.cos(angle) * radius * 0.15, y + math.sin(angle) * radius * 0.15, base_z + height * 0.9])
        horn(mesh, BONE, start, (math.cos(angle) * 0.4, math.sin(angle) * 0.4, 1.0), height * 0.22, radius * 0.06,
             0.25, (math.cos(angle), math.sin(angle), 0), 7 if detail else 4, 8 if detail else 5)
    # щупальца по земле
    if detail:
        for index in range(7):
            angle = turn_rad + index * 2 * math.pi / 7 + local.uniform(-0.2, 0.2)
            outward = np.array([math.cos(angle), math.sin(angle), 0.0])
            start = np.array([x, y, base_z]) + outward * radius * 0.92 + np.array([0, 0, 6])
            path = []
            for t in np.linspace(0, 1, 8):
                wiggle = np.array([-outward[1], outward[0], 0]) * math.sin(t * 3.0 + index) * 22
                path.append(start + outward * radius * 0.9 * t + wiggle + np.array([0, 0, -4 * t]))
            sections = [sp.lens_section(8, 26 * (1 - 0.85 * t), 14 * (1 - 0.8 * t)) for t in np.linspace(0, 1, 8)]
            sp.sweep(mesh, FLESH, path, sections, (0, 0, 1), False, True)
    return mesh


def spore(x, y, base_z, height, turn, detail=True):
    """споровая башня: изогнутый стебель с хитиновыми кольцами и луковица наверху."""
    mesh = props.Mesh()
    angle = math.radians(turn)
    lean = np.array([math.cos(angle), math.sin(angle), 0.0])
    count = 12 if detail else 6
    path = np.array([np.array([x, y, base_z - 6]) + lean * height * 0.18 * t * t + np.array([0, 0, height * 0.82 * t])
                     for t in np.linspace(0, 1, count)])
    sections = [_circle_section(12 if detail else 7, 26 - 12 * t) for t in np.linspace(0, 1, count)]
    rings = sp.sweep(mesh, CARAPACE, path, sections, (-lean[1], lean[0], 0))
    props.caster(rings.reshape(-1, 3))
    if detail:
        for t in (0.25, 0.5, 0.72):
            index = int(t * (count - 1))
            center = path[index]
            sp.ellipsoid_cap(mesh, BONE, center + np.array([0, 0, -5]), (np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])),
                             (30 - 12 * t, 30 - 12 * t, 9), True, True)
    top = path[-1] + np.array([0, 0, height * 0.1])
    blob(mesh, FLESH, top, (height * 0.17, height * 0.15, height * 0.14), turn, detail, True, 0.1, int(x + y) % 997)
    props.caster([top + np.array([sx, sy, sz]) * height * 0.16 for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
    for index in range(5):
        spot_angle = angle + index * 2 * math.pi / 5
        outward = np.array([math.cos(spot_angle), math.sin(spot_angle), 0.25])
        outward /= np.linalg.norm(outward)
        glow_spot(mesh, top + outward * height * 0.15, outward, height * 0.035)
    LIGHTS.append((top[0], top[1], top[2] + 20, 140, GLOW_COLOR))
    # корни
    if detail:
        for index in range(4):
            root_angle = angle + index * math.pi / 2 + 0.6
            outward = np.array([math.cos(root_angle), math.sin(root_angle), 0.0])
            horn(mesh, CARAPACE, np.array([x, y, base_z + 24]), outward * 0.8 + np.array([0, 0, -0.6]), 70, 12, 0.2,
                 outward + np.array([0, 0, -1.0]), 6, 8, 0.2, cast=False)
    return mesh


def spines(x, y, base_z, radius, count, turn, detail=True):
    """гряда шипов: бугор плоти, из него изогнутые шипы наружу и вверх."""
    mesh = props.Mesh()
    local = np.random.default_rng(int(abs(x) * 5 + abs(y) * 3 + count))
    blob(mesh, FLESH, (x, y, base_z - 10), (radius * 0.85, radius * 0.7, 46), turn, detail, False, 0.12, int(abs(x + y)) % 991)
    props.caster([(x + sx * radius * 0.8, y + sy * radius * 0.65, base_z + sz) for sx in (-1, 1) for sy in (-1, 1) for sz in (0, 40)])
    for index in range(count):
        angle = math.radians(turn) + index * 2 * math.pi / count + local.uniform(-0.3, 0.3)
        outward = np.array([math.cos(angle), math.sin(angle), 0.0])
        start = np.array([x, y, base_z + 20]) + outward * radius * 0.35
        length = local.uniform(110, 160)
        horn(mesh, BONE if index % 2 else CARAPACE, start, outward * 0.55 + np.array([0, 0, 1.0]), length, local.uniform(14, 19),
             0.35, outward, 10 if detail else 5, 10 if detail else 6, 0.03)
    return mesh


def ribs(x0, y0, x1, y1, base_z, height, detail=True):
    """два бивня аркой: каждый из своей точки вверх и к другому, концы заходят друг за друга."""
    mesh = props.Mesh()
    first, second = np.array([x0, y0, base_z - 10.0]), np.array([x1, y1, base_z - 10.0])
    span = second - first
    span_flat = np.array([span[0], span[1], 0.0])
    for start, toward in ((first, span_flat), (second, -span_flat)):
        direction = toward / np.linalg.norm(toward) * 0.15 + np.array([0, 0, 1.0])
        horn(mesh, BONE, start, direction, height * 0.95, 26, 1.0, toward, 14 if detail else 7, 12 if detail else 7, 0.08)
        sp.ellipsoid_cap(mesh, FLESH, start + np.array([0, 0, 8]), (np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])),
                         (46, 46, 22), detail, False)
    return mesh


def eggs(x, y, base_z, count, detail=True):
    """кладка: яйца разного размера, светятся изнутри (без столкновений)."""
    mesh = props.Mesh()
    local = np.random.default_rng(int(abs(x) * 7 + abs(y)))
    for index in range(count):
        angle = local.uniform(0, 2 * math.pi)
        distance = local.uniform(0, 60)
        size = local.uniform(14, 22)
        center = (x + math.cos(angle) * distance, y + math.sin(angle) * distance, base_z + size * 0.9)
        sp.ellipsoid_cap(mesh, EGG, center, (np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])),
                         (size, size, size * 1.35), detail, True)
    LIGHTS.append((x, y, base_z + 40, 90, (0.7, 1.0, 0.45)))
    return mesh


# ================================================================ текстуры

def _soft(edge0, edge1, value):
    t = np.clip((value - edge0) / (edge1 - edge0), 0, 1)
    return t * t * (3 - 2 * t)


def _relief(height, strength, ao_radius=5, ao_strength=1.0):
    grad_y, grad_x = np.gradient(height)
    light = np.clip(1 - (grad_x + grad_y) * strength, 0.45, 1.6)
    hollow = np.clip(ndimage.gaussian_filter(height, ao_radius, mode='wrap') - height, 0, None)
    return light * np.clip(1 - hollow * ao_strength, 0.35, 1)


def _image(color):
    return Image.fromarray(np.clip(color, 0, 255).astype(np.uint8))


def _veins(size, seed, count=60, width=1.6):
    """ветвящиеся прожилки (бесшовно): случайные блуждания."""
    local = np.random.default_rng(seed)
    field = np.zeros((size, size))
    for _ in range(count):
        x, y = local.uniform(0, size, 2)
        angle = local.uniform(0, 2 * math.pi)
        for step in range(int(local.integers(40, 160))):
            angle += local.normal(0, 0.25)
            x, y = (x + math.cos(angle) * 1.5) % size, (y + math.sin(angle) * 1.5) % size
            field[int(y), int(x)] = 1
            if local.random() < 0.01:
                angle += local.choice((-1, 1)) * 0.9
    return np.clip(ndimage.gaussian_filter(field, width, mode='wrap') * 8, 0, 1)


def tex_carapace(seed=31, size=512):
    """хитин: пластины-ячейки с выпуклостью, тёмные щели, лиловый отлив, царапины."""
    near, second, cell = sp._cells(size, 70, seed)
    gap = second - near
    plate = np.clip(gap / 10, 0, 1)
    height = plate * 0.6 + 0.4 * np.clip(1 - near / 26, 0, 1)
    tone = np.random.default_rng(seed).uniform(0.8, 1.15, 70)[cell]
    base = np.array([74, 52, 72], float) * tone[..., None]
    shine = np.clip(1 - near / 18, 0, 1)
    color = base + shine[..., None] * np.array([40, 26, 46])
    color *= (0.9 + 0.15 * sp._noise(size, 1.4, seed + 1))[..., None]
    color *= _relief(height * 22, 1.0, 4, 1.4)[..., None]
    color[gap < 2.5] *= 0.35
    return _image(color)


def tex_flesh(seed=41, size=512):
    """плоть: розово-лиловая, влажные блики, прожилки, поры."""
    noise = sp._noise(size, 1.6, seed)
    color = np.array([150, 70, 104], float) * (0.75 + 0.35 * noise)[..., None]
    veins = _veins(size, seed + 1, 80, 1.4)
    color = color * (1 - 0.45 * veins[..., None]) + np.array([90, 20, 60]) * 0.45 * veins[..., None]
    pores = sp._noise(size, 0.3, seed + 2)
    color *= (1 - 0.2 * _soft(0.75, 0.95, pores))[..., None]
    wet = _soft(0.7, 0.9, sp._noise(size, 1.2, seed + 3))
    color += wet[..., None] * np.array([60, 40, 50])
    height = noise * 0.5 + veins * 0.4
    color *= _relief(height * 18, 1.0, 4, 1.0)[..., None]
    return _image(color)


def tex_bone(seed=51, size=512):
    """кость: желтовато-серая, продольные волокна, трещинки, грязь в углублениях."""
    stretched = sp._stretched_noise(size, seed, 10.0)
    noise = sp._noise(size, 1.5, seed + 1)
    color = np.array([196, 182, 150], float) * (0.85 + 0.12 * stretched + 0.12 * noise)[..., None]
    cracks = _veins(size, seed + 2, 30, 0.7)
    color *= (1 - 0.45 * cracks)[..., None]
    grime = _soft(0.55, 0.9, sp._noise(size, 1.3, seed + 3))
    color = color * (1 - 0.35 * grime[..., None]) + np.array([90, 70, 60]) * 0.35 * grime[..., None]
    return _image(color)


def tex_glow(size=128):
    yy, xx = np.mgrid[0:size, 0:size]
    noise = sp._noise(size, 1.3, 61)
    color = np.array([190, 255, 90], float) * (0.75 + 0.3 * noise)[..., None]
    return _image(color)


def tex_egg(size=128):
    noise = sp._noise(size, 1.2, 71)
    veins = _veins(size, 72, 16, 0.9)
    color = np.array([150, 200, 90], float) * (0.6 + 0.4 * noise)[..., None]
    color *= (1 - 0.5 * veins)[..., None]
    return _image(color)


def tex_creep(seed=81, size=1024):
    """слизь (множитель поверх цвета рельефа): прожилки, бугорки, влажные пятна; среднее около
    нейтрального, чтобы граница слизи по треугольникам была мягкой."""
    noise = sp._noise(size, 1.5, seed)
    bumps = sp._noise(size, 0.6, seed + 1)
    veins = _veins(size, seed + 2, 220, 1.6)
    value = 200 + 40 * (noise - 0.5) + 20 * (bumps - 0.5)
    color = np.stack([value * 1.0, value * 0.88, value * 1.0], axis=-1)
    color = color * (1 - 0.5 * veins[..., None]) + np.array([150, 60, 120]) * 0.5 * veins[..., None]
    height = bumps * 0.6 + veins * 0.5
    color *= _relief(height * 16, 1.0, 4, 1.0)[..., None]
    return _image(color)


def tex_ground_detail(seed=91, size=512):
    """пепельная земля (множитель): трещины, мелкие камешки."""
    noise = sp._noise(size, 1.0, seed)
    cracks = _veins(size, seed + 1, 50, 0.8)
    value = 210 + 30 * (noise - 0.5)
    value = value * (1 - 0.35 * cracks)
    pebbles = _soft(0.8, 0.95, sp._noise(size, 0.2, seed + 2))
    value = value * (1 - 0.2 * pebbles)
    return _image(np.stack([value, value * 0.97, value * 0.95], axis=-1))
