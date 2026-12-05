"""Золотые постройки и текстуры карты «Золотые шпили» (wk_spires), 05.12.2026.

Подключается из make_map_spires.py. Постройки — сетки make_props.Mesh (MD3, misc_model):
q3map освещает их по вершинам. Формы свободные: сечения протягиваются вдоль высоты или
кривой (loft, sweep), радиус и форма сечения меняются плавно.

Вторая редакция (05.12.2026, «натуральнее, как Острова»):
  - кромки скруглены: профили и сечения проходят через round_profile / round_polygon (дуга
    в каждом углу), нормали вершин сглажены по сетке — блик переходит с грани на грань;
  - у протяжек свои UV (длина по кольцу и по пути): рисунок идёт вдоль формы без швов
    проекции на оси (make_props.Mesh.add(uvs=...));
  - массивное здание nexus (по образцу Нексуса): скруглённый многогранный цоколь,
    ступенчатое ядро с эмалевыми панелями, изогнутые лапы с голубыми овалами, парящий
    кристалл; четыре стиля пропорций;
  - текстуры фактурные: чеканка, шлифовка, швы с грязью, резьба, царапины.

  nexus     массивное здание (см. выше)
  spire     шпиль: сечение-линза с желобками, сужение к острию, светящиеся полосы
  arch      стрельчатая арка: две ноги и острый верх одной кривой, ребро, светящаяся полоса
  dome      купол: барабан из светлого камня, золотые рёбра, светящийся пояс
  pylon     пилон-укрытие: лепестковое золотое основание и парящий кристалл
  wall      парапет по дуге: тело из светлого камня, золотой карниз
  crystal   большой парящий кристалл над центром с золотым кольцом и тремя лопастями

Материалы (текстуры textures/walker/<имя>): sp_gold, sp_gold_dark, sp_ivory, sp_enamel —
освещаются, у золота и эмали отблеск по карте окружения (make_map_spires.py);
sp_glow, sp_crystal, sp_gem — светятся сами.
"""
import math
import numpy as np
from PIL import Image

import make_props as props

GOLD, GOLD_DARK, IVORY, GLOW, CRYSTAL = 'sp_gold', 'sp_gold_dark', 'sp_ivory', 'sp_glow', 'sp_crystal'
ENAMEL, GEM = 'sp_enamel', 'sp_gem'
# 05.12.2026, третья редакция (ветхость): излом золота — золотистые кристаллы, погасшие кристаллы и овалы
AMBER, CRYSTAL_DARK, GEM_DARK = 'sp_amber', 'sp_crystal_dark', 'sp_gem_dark'
# 05.12.2026: кристалл, мигающий как неисправная лампа дневного света (шейдер - make_map_spires.flicker)
CRYSTAL_FLICKER = 'sp_crystal_flicker'
GLOW_ALONG = 64             # неон: одна трубка текстуры на 64 единицы вдоль полосы (loft)
props.TILE.update({GOLD: 192, GOLD_DARK: 128, IVORY: 160, GLOW: 32, CRYSTAL: 64, ENAMEL: 96, GEM: 48,
                   AMBER: 40, CRYSTAL_DARK: 64, GEM_DARK: 48, CRYSTAL_FLICKER: 64})

HAZE = []                   # (x, y, z, радиус): голубая дымка у кристаллов (рисует игра, cgame)
GEM_LIGHTS = []             # (x, y, z): свет голубых овалов (лампы карты)


# ================================================================ профили и сечения

def round_corners(points, radius, segments, closed):
    """скругляет углы ломаной (N, 2): в каждом углу дуга (квадратичная кривая через угол),
    радиус ограничен 45 % соседних отрезков."""
    points = np.asarray(points, dtype=float)
    count = len(points)
    result = []
    for index in range(count):
        if not closed and index in (0, count - 1):
            result.append(points[index])
            continue
        corner = points[index]
        before = points[index - 1]
        after = points[(index + 1) % count]
        first, second = before - corner, after - corner
        length_first, length_second = np.linalg.norm(first), np.linalg.norm(second)
        if length_first < 1e-6 or length_second < 1e-6:
            result.append(corner)
            continue
        first, second = first / length_first, second / length_second
        cosine = float(np.clip(first @ second, -1, 1))
        if cosine < -0.999:             # прямая
            result.append(corner)
            continue
        half = math.acos(cosine) / 2
        distance = min(radius / max(math.tan(half), 1e-6), 0.45 * length_first, 0.45 * length_second)
        start, end = corner + first * distance, corner + second * distance
        for step in range(segments + 1):
            t = step / segments
            result.append((1 - t) ** 2 * start + 2 * t * (1 - t) * corner + t * t * end)
    return np.array(result)


def round_profile(points, radius, segments=3):
    """профиль (r, z) снизу вверх со скруглёнными изломами."""
    return round_corners(points, radius, segments, closed=False)


def round_polygon(points, radius, segments=3):
    """замкнутое сечение со скруглёнными углами (обход против часовой стрелки сохраняется)."""
    return round_corners(points, radius, segments, closed=True)


def rounded_ngon(sides, radius, rounding, per_corner, turn=0.0):
    """правильный многоугольник (описанный радиус radius) со скруглёнными углами:
    rounding — доля радиуса скругления; per_corner точек на угол (всего sides * per_corner)."""
    corner_radius = rounding * radius
    inner = radius - corner_radius / math.cos(math.pi / sides)
    points = []
    for side in range(sides):
        angle = turn + 2 * math.pi * side / sides
        center = inner * np.array([math.cos(angle), math.sin(angle)])
        for step in range(per_corner):
            theta = angle - math.pi / sides + 2 * math.pi / sides * (step + 0.5) / per_corner
            points.append(center + corner_radius * np.array([math.cos(theta), math.sin(theta)]))
    return np.array(points)


def catmull_rom(points, count):
    """гладкая кривая через точки (Кэтмелл-Ром), count точек равномерно по параметру."""
    points = np.asarray(points, dtype=float)
    padded = np.vstack([2 * points[0] - points[1], points, 2 * points[-1] - points[-2]])
    segments = len(points) - 1
    result = []
    for index in range(count):
        position = index / (count - 1) * segments
        segment = min(int(position), segments - 1)
        t = position - segment
        p0, p1, p2, p3 = padded[segment:segment + 4]
        result.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                             + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    return np.array(result)


# ================================================================ сетки: протягивание сечений

def grid_normals(rings, closed):
    """нормали вершин сетки колец (R, N, 3): вдоль кольца × вдоль протяжки."""
    if closed:
        along_ring = np.roll(rings, -1, axis=1) - np.roll(rings, 1, axis=1)
    else:
        along_ring = np.gradient(rings, axis=1)
    along_path = np.gradient(rings, axis=0)
    normals = np.cross(along_ring, along_path)
    length = np.linalg.norm(normals, axis=-1, keepdims=True)
    length[length == 0] = 1
    return normals / length


def ring_uvs(rings, closed, tile):
    """UV: u — длина по кольцу (от середины кольца), v — средняя длина по протяжке."""
    count_rings, count_points = rings.shape[:2]
    columns = np.concatenate([rings, rings[:, :1]], axis=1) if closed else rings
    steps = np.linalg.norm(np.diff(columns, axis=1), axis=-1)
    along = np.concatenate([np.zeros((count_rings, 1)), np.cumsum(steps, axis=1)], axis=1)
    along -= along[:, -1:] / 2
    path_steps = np.linalg.norm(np.diff(rings, axis=0), axis=-1).mean(axis=1)
    height = np.concatenate([[0.0], np.cumsum(path_steps)])
    u = along / tile
    v = np.repeat(-height[:, None] / tile, columns.shape[1], axis=1)
    return np.stack([u, v], axis=-1)


def glow_uvs(uvs, closed, tile):
    """05.12.2026: неоновая полоса: s - поперёк полосы от 0 до 1 (профиль трубки в текстуре),
    t - вдоль, одна трубка на GLOW_ALONG единиц. Полоса - либо два ряда точек (незамкнутые кольца
    по 2 точки: поперёк - кольцо), либо два кольца (поперёк - протяжка)."""
    rows, columns = uvs.shape[:2]
    result = np.empty_like(uvs)
    if not closed and columns == 2:
        result[..., 0] = np.arange(columns)[None, :] / (columns - 1)
        result[..., 1] = uvs[..., 1] * tile / GLOW_ALONG
    elif rows == 2:
        result[..., 0] = np.arange(rows)[:, None] / (rows - 1)
        result[..., 1] = (uvs[..., 0] - uvs[:, :1, 0]) * tile / GLOW_ALONG
    else:
        return uvs
    return result


def loft(mesh, material, rings, closed=True, cap_start=False, cap_end=False, band_materials=None, normals=None):
    """поверхность по кольцам (R, N, 3). Кольца обходят сечение против часовой стрелки,
    если смотреть по направлению протяжки назад (наружная нормаль = вдоль кольца × вдоль протяжки).
    band_materials — материал каждой полосы между соседними кольцами (иначе material);
    нормали считаются по всей сетке, поэтому на стыке материалов излома нет."""
    rings = np.asarray(rings, dtype=float)
    count_rings, count_points = rings.shape[:2]
    if normals is None:
        normals = grid_normals(rings, closed)
    if band_materials is None:
        band_materials = [material] * (count_rings - 1)
    tile = props.TILE.get(material, 128)
    # шов замкнутого кольца — повтор первого столбца, чтобы u не перескакивал
    if closed:
        positions = np.concatenate([rings, rings[:, :1]], axis=1)
        vertex_normals = np.concatenate([normals, normals[:, :1]], axis=1)
    else:
        positions, vertex_normals = rings, normals
    columns = positions.shape[1]
    start = 0
    while start < count_rings - 1:
        band_material = band_materials[start]
        end = start
        while end + 1 < count_rings - 1 and band_materials[end + 1] == band_material:
            end += 1
        block = positions[start:end + 2]
        block_normals = vertex_normals[start:end + 2]
        uvs = ring_uvs(rings[start:end + 2], closed, props.TILE.get(band_material, tile))
        if band_material == GLOW:
            uvs = glow_uvs(uvs, closed, props.TILE.get(GLOW, tile))
        faces = []
        for ring in range(end - start + 1):
            for point in range(columns - 1):
                a = ring * columns + point
                b = ring * columns + point + 1
                c = (ring + 1) * columns + point + 1
                d = (ring + 1) * columns + point
                faces.append((a, b, c))
                faces.append((a, c, d))
        mesh.add(band_material, block.reshape(-1, 3), block_normals.reshape(-1, 3), faces, uvs.reshape(-1, 2))
        start = end + 1
    for use, ring_index, sign in ((cap_start, 0, -1), (cap_end, count_rings - 1, 1)):
        if not use:
            continue
        ring = rings[ring_index]
        center = ring.mean(axis=0)
        direction = rings[min(ring_index + 1, count_rings - 1)] - rings[max(ring_index - 1, 0)]
        normal = direction.mean(axis=0)
        normal = normal / (np.linalg.norm(normal) or 1) * sign
        cap_positions = np.vstack([center[None], ring])
        cap_faces = []
        for point in range(count_points):
            following = (point + 1) % count_points
            if sign > 0:
                cap_faces.append((0, 1 + point, 1 + following))
            else:
                cap_faces.append((0, 1 + following, 1 + point))
        cap_material = band_materials[0 if sign < 0 else -1]
        mesh.add(cap_material, cap_positions, np.repeat(normal[None], len(cap_positions), axis=0), cap_faces)


def frames_along(path, side_hint):
    """рамки вдоль кривой: касательная T, поперечная W (по подсказке), N = T × W."""
    path = np.asarray(path, dtype=float)
    tangents = np.gradient(path, axis=0)
    tangents /= np.linalg.norm(tangents, axis=1, keepdims=True)
    side = np.asarray(side_hint, dtype=float)
    if side.ndim == 1:
        side = np.repeat(side[None], len(path), axis=0)
    sides = side - tangents * np.einsum('ij,ij->i', tangents, side)[:, None]
    sides /= np.linalg.norm(sides, axis=1, keepdims=True)
    normals = np.cross(tangents, sides)
    return tangents, sides, normals


def sweep_rings(path, sections, side_hint):
    """кольца протяжки без сетки (для разрушенных частей)."""
    _, sides, normals = frames_along(path, side_hint)
    rings = []
    for index, center in enumerate(path):
        section = sections[index]
        rings.append(center + section[:, :1] * sides[index] + section[:, 1:2] * normals[index])
    return np.array(rings)


def sweep(mesh, material, path, sections, side_hint, cap_start=False, cap_end=False):
    """сечения sections[i] (N, 2) в осях (W, N) рамки протягиваются вдоль path."""
    rings = sweep_rings(path, sections, side_hint)
    loft(mesh, material, rings, True, cap_start, cap_end)
    return rings


def revolve(mesh, cx, cy, profile, section_of, band_materials, cap_end=False):
    """тело вращения по профилю (r, z): кольцо на каждой точке — section_of(r) (N, 2)."""
    rings = []
    for radius, z in profile:
        section = section_of(max(radius, 0.01))
        rings.append(np.column_stack([cx + section[:, 0], cy + section[:, 1], np.full(len(section), z)]))
    rings = np.array(rings)
    loft(mesh, band_materials[0], rings, True, False, cap_end, band_materials)
    return rings


def lens_section(count, width, depth, flutes=0.0, flute_count=6, turn=0.0):
    """сечение-линза (ширина width по W, толщина depth по N) с желобками."""
    angles = np.linspace(0, 2 * math.pi, count, endpoint=False)
    radius = 1 + flutes * np.cos(flute_count * angles)
    local_x, local_y = np.cos(angles) * width / 2 * radius, np.sin(angles) * depth / 2 * radius
    cos_turn, sin_turn = math.cos(turn), math.sin(turn)
    return np.stack([local_x * cos_turn - local_y * sin_turn, local_x * sin_turn + local_y * cos_turn], axis=1)


def ellipsoid_cap(mesh, material, center, axes, radii, detail=True, full=False, around=16):
    """половина эллипсоида (или весь при full) по осям axes = (A, B, C): выпуклость по C."""
    center = np.asarray(center, dtype=float)
    axis_a, axis_b, axis_c = (np.asarray(axis, dtype=float) for axis in axes)
    if np.cross(axis_a, axis_b) @ axis_c < 0:        # левая тройка: обход граней был бы внутрь
        axis_b = -axis_b
    around = around if detail else 8
    up = 6 if detail else 3
    low = -up if full else 0
    rings, normals = [], []
    for level in range(low, up + 1):
        phi = math.pi / 2 * level / up
        ring, ring_normals = [], []
        for step in range(around):
            theta = 2 * math.pi * step / around
            local = np.array([math.cos(phi) * math.cos(theta), math.cos(phi) * math.sin(theta), math.sin(phi)])
            ring.append(center + local[0] * radii[0] * axis_a + local[1] * radii[1] * axis_b + local[2] * radii[2] * axis_c)
            gradient = local / np.array(radii)
            normal = gradient[0] * axis_a + gradient[1] * axis_b + gradient[2] * axis_c
            ring_normals.append(normal / (np.linalg.norm(normal) or 1))
        rings.append(ring)
        normals.append(ring_normals)
    rings, normals = np.array(rings), np.array(normals)
    faces = []
    count = len(rings)
    for ring in range(count - 1):
        for step in range(around):
            following = (step + 1) % around
            a, b = ring * around + step, ring * around + following
            c, d = (ring + 1) * around + following, (ring + 1) * around + step
            faces.append((a, b, c))
            faces.append((a, c, d))
    mesh.add(material, rings.reshape(-1, 3), normals.reshape(-1, 3), faces)
    return rings


def orthonormal(axis):
    """две единичные оси, перпендикулярные axis и друг другу."""
    axis = np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    helper = np.array([0.0, 0.0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    first = np.cross(axis, helper)
    first /= np.linalg.norm(first)
    return first, np.cross(axis, first)


def rotation_between(source, target):
    """матрица поворота, переводящая направление source в target."""
    source = np.asarray(source, dtype=float) / np.linalg.norm(source)
    target = np.asarray(target, dtype=float) / np.linalg.norm(target)
    cross = np.cross(source, target)
    cosine = float(source @ target)
    if np.linalg.norm(cross) < 1e-8:
        if cosine > 0:
            return np.eye(3)
        first, _ = orthonormal(source)
        return 2 * np.outer(first, first) - np.eye(3)
    skew = np.array([[0, -cross[2], cross[1]], [cross[2], 0, -cross[0]], [-cross[1], cross[0], 0]])
    return np.eye(3) + skew + skew @ skew / (1 + cosine)


def rotation_about(axis, angle):
    axis = np.asarray(axis, dtype=float) / np.linalg.norm(axis)
    skew = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + math.sin(angle) * skew + (1 - math.cos(angle)) * skew @ skew


def flat_add(mesh, material, triangles, outward):
    """треугольники с нормалью грани (гранёный вид); обход разворачивается наружу по outward
    (один вектор или по вектору на треугольник)."""
    triangles = np.asarray(triangles, dtype=float).copy()
    if not len(triangles):
        return
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    outward = np.broadcast_to(np.asarray(outward, dtype=float), normals.shape)
    flip = np.einsum('ij,ij->i', normals, outward) < 0
    triangles[flip] = triangles[flip][:, [0, 2, 1]]
    normals[flip] *= -1
    normals /= np.linalg.norm(normals, axis=1, keepdims=True) + 1e-9
    mesh.add(material, triangles.reshape(-1, 3), np.repeat(normals, 3, axis=0), np.arange(len(triangles) * 3).reshape(-1, 3))


def bipyramid_axis(mesh, material, center, axis, radius, half_height_top, half_height_bottom, sides=6, turn=0.0):
    """кристалл вдоль оси axis: две пирамиды основаниями друг к другу, грани плоские."""
    center = np.asarray(center, dtype=float)
    axis = np.asarray(axis, dtype=float) / np.linalg.norm(axis)
    first, second = orthonormal(axis)
    angles = turn + 2 * np.pi * np.arange(sides) / sides
    ring = center + radius * (np.cos(angles)[:, None] * first + np.sin(angles)[:, None] * second)
    top, bottom = center + axis * half_height_top, center - axis * half_height_bottom
    triangles, outward = [], []
    for index in range(sides):
        following = (index + 1) % sides
        for apex in (top, bottom):
            triangles.append([ring[index], ring[following], apex])
            outward.append((ring[index] + ring[following]) / 2 - center)
    flat_add(mesh, material, triangles, np.array(outward))
    points = np.vstack([ring, top[None], bottom[None]])
    props.caster(points)
    return points


def bipyramid(mesh, material, center, radius, half_height_top, half_height_bottom, sides=6, turn=0.0):
    """кристалл: две пирамиды основаниями друг к другу (вертикально), грани плоские."""
    return bipyramid_axis(mesh, material, center, (0, 0, 1), radius, half_height_top, half_height_bottom, sides, turn)


def crystal_with_haze(mesh, center, radius, top, bottom, sides, turn, haze_scale=2.6, state='glow'):
    """парящий кристалл: 'glow' — светится, с голубой дымкой (их на карте пять); 'dark' — погас;
    'flicker' — мигает, как неисправная лампа дневного света (05.12.2026)."""
    material = {'glow': CRYSTAL, 'flicker': CRYSTAL_FLICKER}.get(state, CRYSTAL_DARK)
    bipyramid(mesh, material, center, radius, top, bottom, sides, turn)
    if state in ('glow', 'flicker') and not props._caster_pause[0]:          # только у ближней детализации
        HAZE.append((center[0], center[1], center[2], (top + bottom) / 2 * haze_scale))


def gem(mesh, center, along, across, out, length, width, detail=True, dark=False, around=16):
    """голубой овал в золотой оправе: выпуклая линза по out; dark — погасший."""
    ellipsoid_cap(mesh, GOLD_DARK, center - out * 0.5, (along, across, out), (length * 1.28, width * 1.32, 3.2), detail, around=around)
    ellipsoid_cap(mesh, GEM_DARK if dark else GEM, center + out * 0.4, (along, across, out), (length, width, 4.6), detail, around=around)
    if not dark and not props._caster_pause[0]:
        GEM_LIGHTS.append(tuple(center + out * 14))


# ================================================================ разрушения (третья редакция)

def crystal_column(mesh, material, base, axis, radius, length, tip, sides=6, turn=0.0):
    """кристалл-столбик излома: шестигранная призма с острым концом; основание утоплено."""
    base = np.asarray(base, dtype=float)
    axis = np.asarray(axis, dtype=float) / np.linalg.norm(axis)
    first, second = orthonormal(axis)
    angles = turn + 2 * np.pi * np.arange(sides) / sides
    around = np.cos(angles)[:, None] * first + np.sin(angles)[:, None] * second
    low = base - axis * radius * 0.8 + radius * around
    high = base + axis * length + radius * around
    apex = base + axis * (length + tip)
    triangles, outward = [], []
    for index in range(sides):
        following = (index + 1) % sides
        side_out = (around[index] + around[following]) / 2
        triangles += [[low[index], low[following], high[following]], [low[index], high[following], high[index]]]
        outward += [side_out, side_out]
        triangles.append([high[index], high[following], apex])
        outward.append(side_out + axis * 0.6)
    flat_add(mesh, material, triangles, np.array(outward))
    return np.vstack([low, high, apex[None]])


def break_ring(ring, direction, size, local):
    """рваный край излома: точки кольца сдвинуты вдоль direction (сглажено по соседям)."""
    jitter = local.uniform(-0.22, 0.34, len(ring)) * size
    jitter = (np.roll(jitter, 1) + 2 * jitter + np.roll(jitter, -1)) / 4
    return ring + np.outer(jitter, direction)


def fracture(mesh, ring, direction, local, detail=True, shards=True):
    """излом: гранёная поверхность скола (кристаллическая) и щётка одинаковых кристаллов-
    столбиков, растущих из неё (как на образце: золотистые призмы)."""
    ring = np.asarray(ring, dtype=float)
    direction = np.asarray(direction, dtype=float) / np.linalg.norm(direction)
    center = ring.mean(axis=0)
    size = float(np.linalg.norm(ring - center, axis=1).mean())
    count = len(ring)
    middle = center + (ring - center) * 0.55 + np.outer(local.uniform(-0.08, 0.22, count) * size, direction)
    core = center + direction * size * local.uniform(0.0, 0.12)
    triangles = []
    for index in range(count):
        following = (index + 1) % count
        triangles += [[ring[index], ring[following], middle[following]], [ring[index], middle[following], middle[index]],
                      [middle[index], middle[following], core]]
    flat_add(mesh, AMBER, triangles, direction)
    if not shards:
        return
    unit = float(np.clip(size * 0.2, 3.0, 11.0))
    number = int(np.clip(size / 5.5, 4, 14)) if detail else 2
    for _ in range(number):
        index = int(local.integers(count))
        start = center + (ring[index] - center) * math.sqrt(local.random()) * 0.78 + direction * size * 0.04
        axis = direction + local.normal(0, 0.32, 3)
        crystal_column(mesh, AMBER, start, axis, unit * local.uniform(0.85, 1.1), unit * local.uniform(1.8, 2.7),
                       unit * local.uniform(1.0, 1.4), 6, local.uniform(0, math.pi))


def rubble(mesh, center, spread, count, ground_z, local, materials=(GOLD_DARK, GOLD)):
    """обломки у разрушенного: куски (искажённые блоки) и лежащие кристаллы излома."""
    pieces = []
    for _ in range(count):
        angle, distance = local.uniform(0, 2 * math.pi), spread * math.sqrt(local.random())
        x, y = center[0] + math.cos(angle) * distance, center[1] + math.sin(angle) * distance
        if local.random() < 0.55:
            size = local.uniform(6, 15)
            props.chunk(mesh, materials[int(local.integers(len(materials)))], (x, y, ground_z + size * 0.25), size, int(local.integers(1 << 30)))
            pieces.append((x, y, size))
        else:
            unit = local.uniform(2.6, 4.0)
            axis = np.array([math.cos(angle * 3), math.sin(angle * 3), local.uniform(-0.2, 0.5)])
            crystal_column(mesh, AMBER, (x, y, ground_z + unit * 0.4), axis, unit, unit * local.uniform(1.6, 2.6), unit * 1.2, 6,
                           local.uniform(0, math.pi))
    return pieces


def lay_down(rings, pivot, source_axis, target_axis, target_point, roll=0.0):
    """жёстко перенести кусок (кольца): ось source_axis -> target_axis, pivot -> target_point,
    затем повернуть на roll вокруг новой оси (порядок обхода колец сохраняется)."""
    rotation = rotation_about(target_axis, roll) @ rotation_between(source_axis, target_axis)
    return (np.asarray(rings, dtype=float) - pivot) @ rotation.T + np.asarray(target_point, dtype=float)


def fallen_crystal(mesh, x, y, ground_z, radius, top, bottom, angle, local, sides=6):
    """погасший кристалл, упавший на землю: лежит наклонно, наполовину ушёл в плитку; рядом осколки."""
    tilt = local.uniform(-0.35, 0.12)
    axis = np.array([math.cos(angle) * math.cos(tilt), math.sin(angle) * math.cos(tilt), math.sin(tilt)])
    points = bipyramid_axis(mesh, CRYSTAL_DARK, (x, y, ground_z + radius * 0.55), axis, radius, top, bottom, sides, local.uniform(0, 1))
    for _ in range(3):
        offset_angle = angle + local.uniform(-1.4, 1.4)
        distance = (top + bottom) * local.uniform(0.45, 0.8)
        unit = radius * local.uniform(0.16, 0.24)
        crystal_column(mesh, CRYSTAL_DARK, (x + math.cos(offset_angle) * distance, y + math.sin(offset_angle) * distance, ground_z + unit * 0.3),
                       (math.cos(offset_angle * 2), math.sin(offset_angle * 2), local.uniform(-0.1, 0.4)), unit, unit * 2.4, unit * 1.3, 6)
    return points


def round_end_rings(path, sections, side_hint, radius, steps, tip=0.06):
    """скруглённые концы протяжки: за каждым концом ещё несколько колец, толщина (ось N сечения)
    сходит по четверти окружности — торец полукруглый в плане, без острых рёбер. tip — остаток
    толщины на самом конце (доля); его закрывает крышка loft."""
    path = np.asarray(path, dtype=float)
    tangents, _, _ = frames_along(path, side_hint)
    start_points, start_sections, end_points, end_sections = [], [], [], []
    for step in range(steps, 0, -1):
        theta = math.pi / 2 * step / steps
        scale = max(math.cos(theta), tip)
        start_points.append(path[0] - tangents[0] * radius * math.sin(theta))
        start_sections.append(sections[0] * np.array([1.0, scale]))
    for step in range(1, steps + 1):
        theta = math.pi / 2 * step / steps
        scale = max(math.cos(theta), tip)
        end_points.append(path[-1] + tangents[-1] * radius * math.sin(theta))
        end_sections.append(sections[-1] * np.array([1.0, scale]))
    new_path = np.vstack([np.array(start_points), path, np.array(end_points)])
    new_sections = list(start_sections) + list(sections) + list(end_sections)
    return new_path, new_sections


def smooth(value):
    value = np.clip(value, 0, 1)
    return value * value * (3 - 2 * value)


# ================================================================ массивное здание

NEXUS_STYLES = {
    # ярусы ядра: (начало по высоте, радиус) в долях; верх ядра; лапы: вершина, вынос; корона
    0: dict(tiers=[(0.00, 0.62), (0.30, 0.47), (0.52, 0.33), (0.70, 0.21)], top=0.80, claw_top=0.56, claw_out=1.10, crown=False),
    1: dict(tiers=[(0.00, 0.54), (0.34, 0.42), (0.58, 0.30), (0.76, 0.18)], top=0.86, claw_top=0.66, claw_out=1.06, crown=False),
    2: dict(tiers=[(0.00, 0.66), (0.30, 0.52), (0.54, 0.36)], top=0.70, claw_top=0.50, claw_out=1.12, crown=False),
    3: dict(tiers=[(0.00, 0.60), (0.32, 0.46), (0.54, 0.34), (0.72, 0.24)], top=0.80, claw_top=0.58, claw_out=1.08, crown=True),
}
PLINTH = 18                 # высота цоколя


def claw_width(radius, level):
    """ширина лапы (поперёк, по окружности) вдоль её длины: широкая стопа, узкий кончик."""
    return radius * (0.40 - 0.26 * level) * (1 + 0.35 * math.exp(-level * 14)) * (1 - 0.82 * level ** 6)


def claw_depth(radius, level):
    """толщина лапы (от ядра наружу)."""
    return radius * (0.22 - 0.13 * level) * (1 + 0.2 * math.exp(-level * 14)) * (1 - 0.7 * level ** 6)


def nexus_core_profile(radius, height, style, base_z):
    """профиль ядра (r, z) и материал каждой полосы: ярусы — золото, уступы — тёмное золото."""
    tiers = style['tiers']
    points, kinds = [], []
    start = base_z + PLINTH - 2
    for index, (level, fraction) in enumerate(tiers):
        z0 = start + level * height
        z1 = start + (tiers[index + 1][0] if index + 1 < len(tiers) else style['top']) * height
        r = fraction * radius
        span = z1 - z0
        points += [(r * 0.99, z0 + 1), (r * 1.025, z0 + 0.3 * span), (r * 0.965, z0 + 0.8 * span), (r * 0.93, z1 - 4)]
        kinds += ['body'] * 4
        points += [(r * 0.90, z1)]
        kinds += ['ledge']
        if index + 1 < len(tiers):
            points += [(tiers[index + 1][1] * radius * 1.0, z1 + 1)]
            kinds += ['ledge']
    top = start + style['top'] * height
    last = tiers[-1][1] * radius
    points += [(last * 0.70, top + 0.03 * height), (last * 0.38, top + 0.05 * height), (0.0, top + 0.056 * height)]
    kinds += ['dome'] * 3
    return points, kinds


def nexus(x, y, base_z, radius, height, claws, turn_degrees, style_index, detail=True, damage=None):
    """массивное здание; возвращает (сетка, (точки столкновений по частям, высота верха ядра,
    оболочки упавших обломков)). damage: {'claw': номер сломанной лапы}."""
    style = NEXUS_STYLES[style_index]
    mesh = props.Mesh()
    damage = damage or {}
    local = np.random.default_rng(int(abs(x) * 7 + abs(y) * 13 + claws))
    # решения — до геометрии и отдельным генератором: у ближней и дальней детализации одинаковы
    choice = np.random.default_rng(int(abs(x) * 3 + abs(y) * 5 + claws))
    panel_dark = choice.random(claws) < 0.4
    claw_dark = choice.random(claws) < 0.3
    fall_yaw = choice.choice([-1, 1]) * choice.uniform(0.35, 0.6)
    fall_roll = choice.uniform(0, 2 * math.pi)
    fallen_hulls = []
    claw_hulls = []             # 05.12.2026: столкновения лап по третям (робот ходит по цоколю между ними)
    turn = math.radians(turn_degrees)
    per_corner = 6 if detail else 2
    fillet = max(3.0, radius * 0.02)

    def section_of(r):
        return rounded_ngon(claws, r, 0.34, per_corner, turn)

    # ---- цоколь: тёмное золото по бокам, светлый камень сверху
    core_base = style['tiers'][0][1] * radius
    plinth_profile = round_profile([(radius * 1.04, base_z - 6), (radius * 1.04, base_z + PLINTH - 6), (radius * 1.0, base_z + PLINTH),
                                    (core_base * 1.02, base_z + PLINTH)], max(fillet * 1.6, radius * 0.05), 4 if detail else 1)
    # верх цоколя — несколько колец: свет считается по вершинам, и тень ядра не тянется на весь верх
    last_r, last_z = plinth_profile[-2]
    inner_r, inner_z = plinth_profile[-1]
    steps = 6 if detail else 2
    plinth_profile = np.vstack([plinth_profile[:-1]] + [[(last_r + (inner_r - last_r) * step / steps, inner_z)] for step in range(1, steps + 1)])
    count = len(plinth_profile)
    plinth_materials = [GOLD_DARK if plinth_profile[index][1] < base_z + PLINTH - 0.5 or plinth_profile[index + 1][1] < base_z + PLINTH - 0.5
                        else IVORY for index in range(count - 1)]
    plinth_rings = revolve(mesh, x, y, plinth_profile, section_of, plinth_materials)
    props.caster(plinth_rings.reshape(-1, 3))

    # ---- ядро
    profile, kinds = nexus_core_profile(radius, height, style, base_z)
    profile = round_profile(profile, fillet, 3 if detail else 1)
    # материал полосы по высоте: у уступов (горизонтальные участки) — тёмное золото
    materials = []
    for index in range(len(profile) - 1):
        (r0, z0), (r1, z1) = profile[index], profile[index + 1]
        flat = abs(z1 - z0) < 0.6 * abs(r1 - r0)
        materials.append(GOLD_DARK if flat else GOLD)
    core_rings = revolve(mesh, x, y, profile, section_of, materials)
    # тени: по ярусам (каждый выпуклый)
    tiers = style['tiers']
    start = base_z + PLINTH - 2
    bounds = [start + level * height for level, _ in tiers] + [start + style['top'] * height + 0.06 * height]
    for low, high in zip(bounds, bounds[1:]):
        selected = core_rings[(core_rings[:, 0, 2] >= low - 2) & (core_rings[:, 0, 2] <= high + 2)]
        if len(selected) > 1:
            props.caster(selected.reshape(-1, 3))
    top_z = start + style['top'] * height

    # ---- светящиеся пояса над уступами
    if detail:
        for index in range(1, len(tiers)):
            level, fraction = tiers[index]
            z = start + level * height
            ring_radius = fraction * radius * 1.0 + 1.0
            rings = [np.column_stack([x + section_of(ring_radius)[:, 0], y + section_of(ring_radius)[:, 1], np.full(claws * per_corner, z + dz)])
                     for dz in (3.0, 7.5)]
            loft(mesh, GLOW, np.array(rings), True)

    # ---- эмалевые панели с голубым овалом на гранях нижнего яруса
    level0, fraction0 = tiers[0]
    level1 = tiers[1][0]
    z_low, z_high = start + level0 * height, start + level1 * height
    panel_center_z = z_low + 0.46 * (z_high - z_low)
    apothem = fraction0 * radius * 1.025 * math.cos(math.pi / claws) + 1.5
    edge = 2 * fraction0 * radius * math.sin(math.pi / claws)
    panel_width, panel_height = edge * 0.46, (z_high - z_low) * 0.5
    for face in range(claws):
        angle = turn + math.pi / claws + 2 * math.pi * face / claws
        out = np.array([math.cos(angle), math.sin(angle), 0.0])
        side = np.array([-out[1], out[0], 0.0])
        up = np.array([0.0, 0.0, 1.0])
        center = np.array([x, y, panel_center_z]) + out * apothem
        outline = round_polygon([(-panel_width / 2, -panel_height / 2), (panel_width / 2, -panel_height / 2),
                                 (panel_width * 0.36, panel_height / 2), (-panel_width * 0.36, panel_height / 2)],
                                min(panel_width, panel_height) * 0.22, 4 if detail else 1)
        rings = []
        for depth, shrink in ((-3.0, 1.0), (2.2, 1.0), (3.6, 0.92)):
            rings.append(np.array([center + out * depth + side * px * shrink + up * pz * shrink for px, pz in outline]))
        rings = np.array(rings)
        # контур против часовой при взгляде спереди: нормали боков наружу, лицевая — к зрителю
        loft(mesh, GOLD_DARK, rings, True, False, False)
        front = rings[-1]
        positions = np.vstack([front.mean(axis=0)[None], front])
        faces = [(0, 1 + index, 1 + (index + 1) % len(front)) for index in range(len(front))]
        mesh.add(ENAMEL, positions, np.repeat(out[None], len(positions), axis=0), faces)
        gem(mesh, center + out * 3.6, up, side, out, panel_height * 0.26, panel_width * 0.13, detail, dark=bool(panel_dark[face]))

    # ---- лапы
    claw_count = 28 if detail else 9
    out_reach = style['claw_out']
    claw_top = style['claw_top']
    # лапа охватывает ядро: широкая стопа у края цоколя, изгиб наружу, затем к углу ядра
    control = [(0.95, 0.0), (out_reach * 0.97, 0.08), (out_reach * 0.95, 0.18), (0.86, 0.28), (0.75, 0.36),
               (0.67, claw_top * 0.9), (0.63, claw_top), (0.67, claw_top + 0.06)]
    for claw in range(claws):
        angle = turn + 2 * math.pi * claw / claws
        radial = np.array([math.cos(angle), math.sin(angle), 0.0])
        side = np.array([-radial[1], radial[0], 0.0])
        spline = catmull_rom(control, claw_count)
        path = np.array([[x, y, base_z - 4] + radial * rho * radius + np.array([0, 0, zeta * height]) for rho, zeta in spline])
        levels = np.linspace(0, 1, claw_count)
        sections = []
        for level in levels:
            width = claw_width(radius, level)
            depth = claw_depth(radius, level)
            sections.append(lens_section(16 if detail else 6, width, depth, 0.05 if detail else 0, 2))
        rings = sweep_rings(path, sections, side)
        _, sides, normals = frames_along(path, side)
        sign = np.sign(np.einsum('ij,j->i', normals, radial))
        sign[sign == 0] = 1
        normals = normals * sign[:, None]
        broken = damage.get('claw') == claw
        if broken:
            # лапа обломана на 45 % длины: излом с кристаллами, верхний кусок лежит у цоколя
            cut = int(claw_count * 0.45)
            tangent = path[cut] - path[cut - 1]
            tangent /= np.linalg.norm(tangent)
            size = float(np.linalg.norm(rings[cut] - rings[cut].mean(axis=0), axis=1).mean())
            standing = rings[:cut + 1].copy()
            standing[-1] = break_ring(standing[-1], tangent, size, local)
            loft(mesh, GOLD, standing, True)
            fracture(mesh, standing[-1], tangent, local, detail)
            piece = rings[cut:].copy()
            piece[0] = break_ring(piece[0], -tangent, size, local)
            yaw = fall_yaw
            target_axis = np.array([math.cos(angle + yaw), math.sin(angle + yaw), -0.12])
            target_point = np.array([x, y, base_z]) + radial * radius * 1.28 + np.array([0, 0, size * 0.62])
            source_axis = piece[-1].mean(axis=0) - piece[0].mean(axis=0)
            piece = lay_down(piece, piece[0].mean(axis=0), source_axis, target_axis, target_point, fall_roll)
            loft(mesh, GOLD, piece, True, False, True)
            piece_axis = piece[1].mean(axis=0) - piece[0].mean(axis=0)
            fracture(mesh, piece[0], -piece_axis / np.linalg.norm(piece_axis), local, detail)
            rubble(mesh, target_point - radial * size * 1.5, size * 2.2, 7 if detail else 2, base_z, np.random.default_rng(claw * 31 + 7))
            props.caster(standing.reshape(-1, 3))
            props.caster(piece.reshape(-1, 3))
            fallen_hulls.append(piece.reshape(-1, 3))
            half = len(standing) // 2
            claw_hulls += [standing[:half + 1].reshape(-1, 3), standing[half:].reshape(-1, 3)]
        else:
            loft(mesh, GOLD, rings, True, False, True)
            for low, high in ((0, claw_count // 3 + 1), (claw_count // 3, 2 * claw_count // 3 + 1), (2 * claw_count // 3, claw_count)):
                props.caster(rings[low:high].reshape(-1, 3))
                claw_hulls.append(rings[low:high].reshape(-1, 3))
        # голубой овал на внешней стороне у основания
        index = int(claw_count * 0.17)
        depth = claw_depth(radius, levels[index])
        width = claw_width(radius, levels[index])
        tangent = path[min(index + 1, claw_count - 1)] - path[max(index - 1, 0)]
        tangent /= np.linalg.norm(tangent)
        # 05.12.2026: лапа у основания сильно изогнута: длинный овал (0.5 ширины) концами уходил в
        # поверхность, и край окна получался угловатым; короче, чуть выше над поверхностью, 32 сегмента
        gem(mesh, path[index] + normals[index] * (depth * 0.47 + 1.2), tangent, sides[index], normals[index], width * 0.34, width * 0.2, detail,
            dark=broken or bool(claw_dark[claw]), around=32)
        # светящаяся полоса по наружному ребру (у сломанной лапы погасла)
        if detail and not broken:
            strip = []
            for step in range(int(claw_count * 0.3), int(claw_count * 0.8)):
                depth = claw_depth(radius, levels[step])
                surface = path[step] + normals[step] * depth * 0.5 * 1.012
                strip.append([surface - sides[step] * 1.8, surface + sides[step] * 1.8])
            # без разворота полоса смотрит по -N исходной рамки: наружу только при sign < 0
            loft(mesh, GLOW, np.array(strip)[:, ::-1] if sign[0] > 0 else np.array(strip), closed=False)

    # ---- корона (стиль 3): кольцо шипов вокруг верхнего яруса
    if style['crown']:
        top_radius = tiers[-1][1] * radius * 0.93
        for spike in range(2 * claws):
            angle = turn + math.pi * spike / claws
            radial = np.array([math.cos(angle), math.sin(angle), 0.0])
            side = np.array([-radial[1], radial[0], 0.0])
            base = np.array([x, y, top_z - 0.06 * height]) + radial * top_radius
            spike_path = np.array([base + radial * radius * 0.08 * t * t + np.array([0, 0, height * 0.13 * t]) for t in np.linspace(0, 1, 8 if detail else 3)])
            sections = [lens_section(10 if detail else 5, radius * 0.07 * (1 - 0.9 * t), radius * 0.045 * (1 - 0.9 * t), 0, 2)
                        for t in np.linspace(0, 1, len(spike_path))]
            rings = sweep(mesh, GOLD_DARK, spike_path, sections, side, False, True)
            props.caster(rings.reshape(-1, 3))

    # ---- кристалл над ядром и три осколка
    crystal_z = top_z + 0.056 * height + radius * 0.26 + 34
    crystal_with_haze(mesh, (x, y, crystal_z), radius * 0.13, radius * 0.36, radius * 0.26, 6 if detail else 4, turn,
                      state='flicker' if damage.get('flicker') else 'glow')
    for shard in range(3):
        angle = turn + 0.5 + 2 * math.pi * shard / 3
        shard_center = (x + math.cos(angle) * radius * 0.30, y + math.sin(angle) * radius * 0.30, crystal_z - radius * 0.16)
        bipyramid(mesh, CRYSTAL_DARK, shard_center, radius * 0.035, radius * 0.10, radius * 0.07, 5 if detail else 3, angle)

    # столкновения: цоколь с низом ядра, лапы; упавшие обломки — отдельные оболочки
    # 05.12.2026: [цоколь, лапы по частям...] - на цоколь можно зайти (высота PLINTH)
    collision = [plinth_rings.reshape(-1, 3)] + claw_hulls
    return mesh, (collision, top_z, fallen_hulls)


# ================================================================ шпиль

def spire(x, y, base_z, height, radius, variant, detail=True, damage=None):
    """шпиль; возвращает (сетка, (точки для столкновений нижней части, оболочки упавших обломков)).
    damage: {'break': доля высоты излома, 'fall': азимут падения верхушки, градусы}."""
    mesh = props.Mesh()
    damage = damage or {}
    local = np.random.default_rng(int(abs(x) * 11 + abs(y) * 3 + height))
    rings_count = max(8, int(height / (14 if detail else 48)))
    points_count = 28 if detail else 10
    heights = np.linspace(0, 1, rings_count)
    turn = math.radians((x * 7 + y * 13) % 360)
    if variant == 0:          # вздутие на трети высоты
        profile = (0.78 + 0.42 * np.sin(np.pi * np.clip(heights * 1.4, 0, 1))) * (1 - heights) ** 0.55
        width_ratio, twist, lean = 0.62, 0.6, 0.0
    elif variant == 1:        # игла
        profile = (1 - heights) ** 0.9 * (1 + 0.15 * np.exp(-heights * 20))
        width_ratio, twist, lean = 0.8, 0.2, 0.0
    elif variant == 2:        # плоский клинок с поворотом
        profile = (0.9 + 0.2 * np.sin(np.pi * heights)) * (1 - heights) ** 0.7
        width_ratio, twist, lean = 0.42, 1.6, 0.0
    else:                     # рог: изгиб в сторону
        profile = (1 - heights) ** 0.75 * (1 + 0.1 * np.sin(np.pi * heights * 2))
        width_ratio, twist, lean = 0.7, 0.3, 0.16
    profile = np.maximum(profile, 0.012)
    flare = 1 + 0.35 * np.exp(-heights * height / 18)          # расширение у самой земли
    lean_direction = (math.cos(turn), math.sin(turn))
    rings = []
    for index, level in enumerate(heights):
        size = radius * profile[index] * flare[index]
        section = lens_section(points_count, 2 * size, 2 * size * width_ratio, 0.07 if detail else 0, 6, turn + twist * level)
        offset = lean * height * level * level
        cx = x + lean_direction[0] * offset
        cy = y + lean_direction[1] * offset
        rings.append(np.column_stack([cx + section[:, 0], cy + section[:, 1], np.full(points_count, base_z + height * level)]))
    rings = np.array(rings)
    rings[-1, :, :2] = rings[-1, :, :2].mean(axis=0)            # острие
    fallen_hulls = []
    broken = 'break' in damage
    cut = max(3, int(rings_count * damage['break'])) if broken else rings_count - 1
    if broken:
        # излом с кристаллами; верхушка лежит рядом, сколом к шпилю
        direction = rings[cut].mean(axis=0) - rings[cut - 1].mean(axis=0)
        direction /= np.linalg.norm(direction)
        size = float(np.linalg.norm(rings[cut] - rings[cut].mean(axis=0), axis=1).mean())
        standing = rings[:cut + 1].copy()
        standing[-1] = break_ring(standing[-1], direction, size, local)
        loft(mesh, GOLD, standing, True)
        fracture(mesh, standing[-1], direction, local, detail)
        piece = rings[cut:].copy()
        piece[0] = break_ring(piece[0], -direction, size, local)
        fall = math.radians(damage['fall'])
        out = np.array([math.cos(fall), math.sin(fall), 0.0])
        target_point = np.array([x, y, base_z]) + out * radius * 1.9 + np.array([0, 0, size * 0.6])
        piece = lay_down(piece, piece[0].mean(axis=0), piece[-1].mean(axis=0) - piece[0].mean(axis=0),
                         np.array([out[0], out[1], -0.07]), target_point, 0.7)
        loft(mesh, GOLD, piece, True)
        piece_axis = piece[1].mean(axis=0) - piece[0].mean(axis=0)
        fracture(mesh, piece[0], -piece_axis / np.linalg.norm(piece_axis), local, detail)
        rubble(mesh, np.array([x, y]) + out[:2] * radius * 1.2, radius * 1.6, 9 if detail else 3, base_z,
               np.random.default_rng(int(abs(x) + abs(y))))
        half = len(piece) // 2
        props.caster(piece[:half + 1].reshape(-1, 3))
        props.caster(piece[half:].reshape(-1, 3))
        fallen_hulls += [piece[:half + 1].reshape(-1, 3), piece[half:].reshape(-1, 3)]
    else:
        loft(mesh, GOLD, rings, True, False, False)
    # цоколь тёмного золота: скруглённый край
    base_profile = round_profile([(1.22, base_z - 6), (1.22, base_z + 8), (1.08, base_z + 14), (0.98, base_z + 15)], 4.0, 3 if detail else 1)
    base_rings = []
    for scale, z in base_profile:
        section = lens_section(points_count, 2 * radius * scale * flare[0], 2 * radius * scale * width_ratio * flare[0], 0, 6, turn)
        base_rings.append(np.column_stack([x + section[:, 0], y + section[:, 1], np.full(points_count, z)]))
    loft(mesh, GOLD_DARK, np.array(base_rings), True, False, True)
    # светящиеся полосы по двум узким сторонам линзы (у сломанных погасли)
    if detail and not broken:
        for side in (0.5 * math.pi, 1.5 * math.pi):
            strip = []
            for index in range(int(rings_count * 0.1), int(rings_count * 0.72)):
                level = heights[index]
                angle = turn + twist * level + side
                center = rings[index].mean(axis=0)
                size = radius * profile[index] * flare[index]
                out = np.array([math.cos(angle), math.sin(angle), 0.0])
                across = np.array([-out[1], out[0], 0.0])
                surface = center + out * size * width_ratio * 1.04
                strip.append([surface - across * 2.6, surface + across * 2.6])
            strip = np.array(strip)
            if len(strip) > 1:
                loft(mesh, GLOW, strip, closed=False)
    # две изогнутые лопасти от основания (как крылья): вверх и наружу, концы к телу шпиля
    if variant in (0, 1, 3):
        for side in (0.0, math.pi):
            angle = turn + side
            out = np.array([math.cos(angle), math.sin(angle), 0.0])
            across = np.array([-out[1], out[0], 0.0])
            base_center = np.array([x, y, base_z])
            top_level = 0.5 if variant != 1 else 0.38
            top_index = min(int(rings_count * top_level), cut - 2)
            top_size = radius * profile[top_index] * flare[top_index]
            start = base_center + out * radius * 1.05 + np.array([0, 0, 6])
            control = base_center + out * radius * (2.3 if variant != 1 else 1.9) + np.array([0, 0, height * heights[top_index] * 0.45])
            end = rings[top_index].mean(axis=0) + out * top_size * 0.85
            blade_path = np.array([start * (1 - t) ** 2 + 2 * control * t * (1 - t) + end * t * t
                                   for t in np.linspace(0, 1, 16 if detail else 5)])
            levels = np.linspace(0, 1, len(blade_path))
            sections = [lens_section(10 if detail else 4, 8 - 3.5 * level, 32 - 23 * level, 0, 4) for level in levels]
            blade_path, sections = round_end_rings(blade_path, sections, across, 4.0, 3 if detail else 1)
            sweep(mesh, GOLD_DARK, blade_path, sections, across, True, True)
            props.caster(blade_path)
    # кристалл у вздутых шпилей и клинков: погас; у сломанных упал
    if variant in (0, 2):
        if broken:
            fall = math.radians(damage['fall'])
            reach = radius * 1.9 + height * (1 - damage['break']) * 1.15
            fallen_hulls.append(fallen_crystal(mesh, x + math.cos(fall + 0.25) * reach, y + math.sin(fall + 0.25) * reach, base_z,
                                               radius * 0.42, radius * 0.9, radius * 0.6, fall + 1.2, np.random.default_rng(int(abs(x)))))
        else:
            top_z = base_z + height * 0.82
            center = rings[int(rings_count * 0.82)].mean(axis=0)
            crystal_with_haze(mesh, (center[0], center[1], top_z + height * 0.16 + 24), radius * 0.42, radius * 0.9, radius * 0.6,
                              6 if detail else 4, turn, state='dark')
    standing_rings = rings[:cut + 1]
    half = len(standing_rings) // 2
    props.caster(standing_rings[:half + 1].reshape(-1, 3))
    props.caster(standing_rings[half:].reshape(-1, 3))
    props.caster(np.array(base_rings).reshape(-1, 3))
    collision = standing_rings[heights[:cut + 1] * height < 170].reshape(-1, 3)
    return mesh, (collision, fallen_hulls)


# ================================================================ арка

def arch_path(start, end, base_z, height, count):
    """стрельчатая кривая: вертикальные ноги, острая вершина."""
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    parameter = np.linspace(0, 1, count)
    parameter = 0.5 - 0.5 * np.cos(np.pi * parameter)
    lift = height * (1 - np.abs(2 * parameter - 1)) ** 0.55
    horizontal = start[None] + (end - start)[None] * parameter[:, None]
    return np.column_stack([horizontal, base_z + lift])


def arch_fallen_place(start, end, side):
    """где лежит обрушенная середина арки: (центр на земле, направление вдоль куска)."""
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    chord = end - start
    across = np.array([-chord[1], chord[0]]) / np.linalg.norm(chord)
    return (start + end) / 2 + across * side * 48, chord / np.linalg.norm(chord)


def arch(start, end, base_z, height, detail=True, damage=None, crystal='none'):
    """арка между ногами start и end; возвращает (сетка, списки точек столкновений).
    damage: {'break': (t1, t2), 'side': ±1} — середина между долями t1 и t2 обрушилась и лежит
    сбоку; crystal: 'dark' — погасший кристалл над вершиной, 'none' — без кристалла."""
    mesh = props.Mesh()
    damage = damage or {}
    local = np.random.default_rng(int(abs(start[0]) * 5 + abs(start[1]) * 7 + height))
    count = 52 if detail else 16
    points_count = 16 if detail else 6
    path = arch_path(start, end, base_z, height, count)
    direction = np.array([end[0] - start[0], end[1] - start[1], 0.0])
    across = np.array([-direction[1], direction[0], 0.0]) / np.linalg.norm(direction)
    parameter = np.linspace(0, 1, count)
    middle = 1 - np.abs(2 * parameter - 1)
    sections = [lens_section(points_count, 38 - 17 * level, 31 - 14 * level, 0.05 if detail else 0, 4) for level in middle]
    rings = sweep_rings(path, sections, across)
    tangents, sides, normals = frames_along(path, across)
    collisions = []
    broken = 'break' in damage
    if broken:
        first_cut, second_cut = (int(count * share) for share in damage['break'])
        sizes = [float(np.linalg.norm(rings[index] - rings[index].mean(axis=0), axis=1).mean()) for index in (first_cut, second_cut)]
        standing = rings[:first_cut + 1].copy()
        standing[-1] = break_ring(standing[-1], tangents[first_cut], sizes[0], local)
        loft(mesh, GOLD, standing, True)
        fracture(mesh, standing[-1], tangents[first_cut], local, detail)
        stump = rings[second_cut:].copy()
        stump[0] = break_ring(stump[0], -tangents[second_cut], sizes[1], local)
        loft(mesh, GOLD, stump, True)
        fracture(mesh, stump[0], -tangents[second_cut], local, detail)
        # обрушенная середина: лежит на боку рядом с аркой
        piece = rings[first_cut:second_cut + 1].copy()
        piece[0] = break_ring(piece[0], -tangents[first_cut], sizes[0], local)
        piece[-1] = break_ring(piece[-1], tangents[second_cut], sizes[1], local)
        centers = piece.mean(axis=1)
        chord = centers[-1] - centers[0]
        axis_one = chord / np.linalg.norm(chord)
        bulge = centers[len(centers) // 2] - (centers[0] + centers[-1]) / 2
        axis_three = bulge - axis_one * (bulge @ axis_one)
        axis_three /= np.linalg.norm(axis_three)
        axis_two = np.cross(axis_three, axis_one)
        place, lying = arch_fallen_place(start, end, damage.get('side', 1))
        yaw = 0.25 * damage.get('side', 1)
        target_one = np.array([lying[0] * math.cos(yaw) - lying[1] * math.sin(yaw), lying[0] * math.sin(yaw) + lying[1] * math.cos(yaw), 0.0])
        target_three = np.array([-target_one[1], target_one[0], 0.0]) * damage.get('side', 1)
        target_two = np.cross(target_three, target_one)
        rotation = np.column_stack([target_one, target_two, target_three]) @ np.column_stack([axis_one, axis_two, axis_three]).T
        pivot = (centers[0] + centers[-1]) / 2
        piece = (piece - pivot) @ rotation.T
        piece += np.array([place[0], place[1], base_z - 3 - piece[..., 2].min()])
        loft(mesh, GOLD, piece, True)
        for end_index, neighbour in ((0, 1), (-1, -2)):
            outward = piece[end_index].mean(axis=0) - piece[neighbour].mean(axis=0)
            fracture(mesh, piece[end_index], outward / np.linalg.norm(outward), local, detail)
        rubble(mesh, place, 70, 10 if detail else 3, base_z, np.random.default_rng(int(abs(place[0]) + abs(place[1]))))
        for part in (standing, stump, piece):
            for first in range(0, len(part) - 1, 6):
                chunk_points = part[first:first + 7].reshape(-1, 3)
                props.caster(chunk_points)
                collisions.append(chunk_points)
    else:
        loft(mesh, GOLD, rings, True)
        if detail:
            center = np.array([(start[0] + end[0]) / 2, (start[1] + end[1]) / 2, base_z])
            outward = path - center
            sign = np.sign(np.einsum('ij,ij->i', outward, normals))
            sign[sign == 0] = 1
            rib_path = path + normals * (sign * (17 - 7 * middle))[:, None]
            rib_sections = [lens_section(8, 12 - 4 * level, 9, 0, 4) for level in middle]
            sweep(mesh, GOLD_DARK, rib_path, rib_sections, across)
            inner = []
            for index in range(int(count * 0.15), int(count * 0.85)):
                surface = path[index] - normals[index] * sign[index] * (15.5 - 7 * middle[index]) * 1.02
                inner.append([surface - across * 3, surface + across * 3])
            loft(mesh, GLOW, np.array(inner), closed=False)
        for first in range(0, count - 1, 6):
            piece = rings[first:first + 7].reshape(-1, 3)
            props.caster(piece)
            collisions.append(piece)
        if crystal == 'dark':
            apex = path[count // 2]
            crystal_with_haze(mesh, (apex[0], apex[1], apex[2] + 34), 11, 26, 16, 6 if detail else 4, math.atan2(direction[1], direction[0]),
                              state='dark')
    for foot in (start, end):
        plinth_profile = round_profile([(1.0, base_z - 6), (1.0, base_z + 14), (0.86, base_z + 22), (0.7, base_z + 24)], 4.0, 3 if detail else 1)
        plinth = []
        for scale, z in plinth_profile:
            section = lens_section(points_count, 60 * scale, 54 * scale, 0, 4, math.atan2(direction[1], direction[0]))
            plinth.append(np.column_stack([foot[0] + section[:, 0], foot[1] + section[:, 1], np.full(points_count, z)]))
        loft(mesh, GOLD_DARK, np.array(plinth), True, False, True)
        props.caster(np.array(plinth).reshape(-1, 3))
    return mesh, collisions


# ================================================================ купол

def dome(x, y, base_z, radius, height, detail=True, crystal='dark'):
    """купол; crystal: 'dark' — погасший кристалл на шпиле, 'fallen' — упал к подножию."""
    mesh = props.Mesh()
    points_count = 56 if detail else 16
    drum_top = base_z + height * 0.42
    angles = np.linspace(0, 2 * math.pi, points_count, endpoint=False)
    circle = np.stack([np.cos(angles), np.sin(angles)], axis=1)

    def section_of(r):
        return circle * r

    # барабан со скруглённым цоколем, поясом и карнизом
    top_radius = radius * 0.96
    drum = round_profile([(radius + 9, base_z - 6), (radius + 9, base_z + 12), (radius + 1, base_z + 20), (radius, base_z + 26),
                          (radius * 0.965, drum_top - 4), (top_radius + 13, drum_top + 6), (top_radius + 13, drum_top + 13),
                          (top_radius, drum_top + 19)], 4.5, 3 if detail else 1)
    materials = []
    for index in range(len(drum) - 1):
        z_low = min(drum[index][1], drum[index + 1][1])
        materials.append(GOLD_DARK if z_low < base_z + 19 else (GOLD if z_low > drum_top - 5 else IVORY))
    drum_rings = revolve(mesh, x, y, drum, section_of, materials)
    band_z = base_z + (drum_top - base_z) * 0.62
    loft(mesh, GLOW, np.array([np.column_stack([x + circle[:, 0] * (radius * 0.982 + 1.2), y + circle[:, 1] * (radius * 0.982 + 1.2),
                                                np.full(points_count, z)]) for z in (band_z - 7, band_z + 7)]), True)
    # чаша
    dome_height = height - (drum_top - base_z) - 40
    phis = np.linspace(0, math.pi / 2, 16 if detail else 5)
    cap_profile = [(top_radius * math.cos(phi) + 0.5, drum_top + 19 + dome_height * math.sin(phi)) for phi in phis]
    cap_profile[-1] = (0.0, cap_profile[-1][1])
    cap = revolve(mesh, x, y, cap_profile, section_of, [GOLD] * (len(cap_profile) - 1))
    rib_count = 12
    rib_section = round_polygon([(-7, -6), (7, -6), (5, 6), (-5, 6)], 2.5, 2)
    for index in range(rib_count):
        angle = 2 * math.pi * (index + 0.5) / rib_count
        out = np.array([math.cos(angle), math.sin(angle), 0.0])
        side = np.array([-out[1], out[0], 0.0])
        drum_path = np.array([[x + out[0] * (radius + 5), y + out[1] * (radius + 5), z] for z in np.linspace(base_z + 20, drum_top - 2, 6 if detail else 2)])
        drum_path, sections = round_end_rings(drum_path, [rib_section] * len(drum_path), side, 3.0, 2 if detail else 1)
        sweep(mesh, GOLD, drum_path, sections, side, True, True)
        if detail and index % 2 == 0:
            meridian = np.array([[x + out[0] * (top_radius * math.cos(phi) + 4), y + out[1] * (top_radius * math.cos(phi) + 4),
                                  drum_top + 19 + dome_height * math.sin(phi) + 3 * math.sin(phi)] for phi in np.linspace(0.02, math.pi / 2 - 0.12, 12)])
            meridian, sections = round_end_rings(meridian, [rib_section * 0.7] * len(meridian), side, 2.5, 2)
            sweep(mesh, GOLD_DARK, meridian, sections, side, True, True)
    finial_profile = round_profile([(12, drum_top + 19 + dome_height - 6), (9, drum_top + 19 + dome_height + 18), (2, drum_top + 19 + dome_height + 44)], 2.0, 2)
    revolve(mesh, x, y, finial_profile, section_of, [GOLD_DARK] * (len(finial_profile) - 1), True)
    extra = []
    if crystal == 'fallen':
        local = np.random.default_rng(int(abs(x) + abs(y)))
        angle = local.uniform(0, 2 * math.pi)
        extra.append(fallen_crystal(mesh, x + math.cos(angle) * (radius + 46), y + math.sin(angle) * (radius + 46), base_z,
                                    10, 22, 14, angle + 1.0, local))
    else:
        crystal_with_haze(mesh, (x, y, drum_top + 19 + dome_height + 64), 10, 22, 14, 6 if detail else 4, 0.0, state='dark')
    props.caster(drum_rings.reshape(-1, 3))
    props.caster(cap.reshape(-1, 3))
    return mesh, drum_top + 19, cap.reshape(-1, 3), extra


# ================================================================ пилон

def pylon(x, y, base_z, turn_degrees, detail=True, crystal='dark'):
    """пилон; crystal: 'dark' — погасший кристалл висит ниже, 'fallen' — лежит у основания.
    Возвращает (сетка, (точки столкновений, оболочки упавшего))."""
    mesh = props.Mesh()
    points_count = 48 if detail else 12
    turn = math.radians(turn_degrees)
    lobes = 3 + int(abs(x * 3 + y * 5)) % 3                    # три, четыре или пять лепестков
    angles = np.linspace(0, 2 * math.pi, points_count, endpoint=False)
    petals = 0.74 + 0.26 * np.cos(lobes * (angles - turn))

    def section_of(r):
        return np.stack([np.cos(angles) * r * petals, np.sin(angles) * r * petals], axis=1)

    profile = round_profile([(50, base_z - 6), (50, base_z + 6), (47, base_z + 12), (42, base_z + 34), (32, base_z + 62), (35, base_z + 80),
                             (27, base_z + 88), (0.5, base_z + 90)], 4.5, 3 if detail else 1)
    materials = [GOLD_DARK if profile[index][1] < base_z + 10 else GOLD for index in range(len(profile) - 1)]
    rings = revolve(mesh, x, y, profile, section_of, materials)
    extra = []
    if crystal == 'fallen':
        local = np.random.default_rng(int(abs(x) * 3 + abs(y)))
        angle = turn + local.uniform(0.6, 1.6)
        extra.append(fallen_crystal(mesh, x + math.cos(angle) * 96, y + math.sin(angle) * 96, base_z, 24, 50, 36, angle + 1.3, local))
    else:
        crystal_with_haze(mesh, (x, y, base_z + 128), 24, 50, 36, 6 if detail else 4, turn, state='dark')
    props.caster(rings.reshape(-1, 3))
    return mesh, (rings.reshape(-1, 3), extra)


# ================================================================ парапет

def wall(cx, cy, radius, start, end, base_z, height, detail=True, ends=('round', 'round')):
    """парапет по дуге; ends — вид торцов: 'round' (полукруглый в плане) или 'broken' (излом с
    кристаллами и обломки у подножия). Возвращает (сетка, четырёхугольники столкновений)."""
    mesh = props.Mesh()
    local = np.random.default_rng(int(abs(cx) + abs(cy) * 3 + start * 7 + end))
    span = (end - start) % 360 or 360
    count = max(3, int(span * radius * math.pi / 180 / (18 if detail else 60)) + 1)
    azimuths = np.radians(start + span * np.linspace(0, 1, count))
    path_points = np.column_stack([cx + radius * np.cos(azimuths), cy + radius * np.sin(azimuths)])
    up = np.array([0.0, 0.0, 1.0])
    body_height = height - 10
    # сечение в осях (W = вверх, N = наружу); углы скруглены
    body = round_polygon([[-6, -13], [body_height, -11], [body_height, 11], [-6, 13]], 3.0, 3 if detail else 1)
    coping = round_polygon([[body_height - 2, -15], [body_height + 6, -16.5], [height, -9], [height, 9], [body_height + 6, 16.5],
                            [body_height - 2, 15]], 3.0, 3 if detail else 1)
    path = np.column_stack([path_points, np.full(count, base_z)])
    tangents, _, _ = frames_along(path, up)
    for material, section, end_radius in ((IVORY, body, 12.0), (GOLD, coping, 15.0)):
        sections = [section] * count
        # 05.12.2026: остаток толщины на торце 1.2 % (0.3 единицы): крышка шириной 1.5 единицы
        # (при 6 %) была видна светлой полосой во всю высоту
        rounded_path, rounded_sections = round_end_rings(path, sections, up, end_radius, 4 if detail else 1, 0.012)
        steps = 4 if detail else 1
        rings = sweep_rings(rounded_path, rounded_sections, up)
        # излом вместо полукруглого торца: кольца закругления отбрасываются, край рваный
        first, last = 0, len(rings)
        if ends[0] == 'broken':
            first = steps
            rings[first] = break_ring(rings[first], -tangents[0], 12.0, local)
        if ends[1] == 'broken':
            last = len(rings) - steps
            rings[last - 1] = break_ring(rings[last - 1], tangents[-1], 12.0, local)
        rings = rings[first:last]
        # 05.12.2026: торец закругления сходится до 6 % толщины, а не до нуля - без крышки там
        # оставалась сквозная щель во всю высоту (видна тёмной линией); 'round' - с крышкой
        # нормали на самом конце скругления: у почти нулевой толщины сетка даёт по бокам ±N, и
        # на торце виден излом света; там нормаль - вдоль протяжки наружу (верх и низ сечения - как были)
        ring_normals = grid_normals(rings, True)
        for kind, ring_index, outward in ((ends[0], 0, -tangents[0]), (ends[1], len(rings) - 1, tangents[-1])):
            if kind != 'round':
                continue
            side = np.cross(up, outward)
            side /= np.linalg.norm(side) or 1
            tip = ring_normals[ring_index]
            sideways = tip @ side
            adjusted = tip - sideways[:, None] * side[None] + np.abs(sideways)[:, None] * outward[None]
            ring_normals[ring_index] = adjusted / np.maximum(np.linalg.norm(adjusted, axis=1, keepdims=True), 1e-6)
        loft(mesh, material, rings, True, ends[0] == 'round', ends[1] == 'round', normals=ring_normals)
        if ends[0] == 'broken':
            fracture(mesh, rings[0], -tangents[0], local, detail, shards=material == IVORY)
        if ends[1] == 'broken':
            fracture(mesh, rings[-1], tangents[-1], local, detail, shards=material == IVORY)
    if detail:
        band = np.array([[body_height * 0.45, -11.7], [body_height * 0.45 + 6, -11.5], [body_height * 0.45 + 6, 11.5],
                         [body_height * 0.45, 11.7]], dtype=float)
        # 05.12.2026: неон - две полосы (снаружи и внутри), у каждой своя развёртка поперёк (glow_uvs)
        band_rings = sweep_rings(path, [band] * count, up)
        loft(mesh, GLOW, band_rings[:, [0, 1]], closed=False)
        loft(mesh, GLOW, band_rings[:, [2, 3]], closed=False)
    for end_index, kind in enumerate(ends):
        if kind == 'broken':
            point = path_points[0] - tangents[0][:2] * 30 if end_index == 0 else path_points[-1] + tangents[-1][:2] * 30
            rubble(mesh, point, 46, 9 if detail else 3, base_z, np.random.default_rng(int(abs(point[0]) + abs(point[1]))),
                   (IVORY, IVORY, GOLD))
    quads = []
    for index in range(count - 1):
        first_point, second_point = path_points[index], path_points[index + 1]
        tangent = (second_point - first_point) / np.linalg.norm(second_point - first_point)
        normal = np.array([-tangent[1], tangent[0]])
        quad = [first_point - normal * 12, second_point - normal * 12, second_point + normal * 12, first_point + normal * 12]
        quads.append(quad)
        props.caster([(px, py, base_z - 4) for px, py in quad] + [(px, py, base_z + height) for px, py in quad])
    return mesh, quads


# ================================================================ кристалл над центром

def great_crystal(x, y, center_z, detail=True):
    mesh = props.Mesh()
    crystal_with_haze(mesh, (x, y, center_z), 58, 150, 120, 8 if detail else 6, 0.2, 2.0)
    bipyramid(mesh, CRYSTAL_DARK, (x + 70, y - 30, center_z - 60), 16, 40, 30, 6, 0.9)
    bipyramid(mesh, CRYSTAL_DARK, (x - 64, y + 44, center_z - 40), 14, 34, 26, 6, 0.4)
    ring_radius, tube = 170, 10
    count = 72 if detail else 24
    tube_count = 12 if detail else 5
    tilt = math.radians(10)
    path = []
    for index in range(count + 1):
        angle = 2 * math.pi * index / count
        px, py = ring_radius * math.cos(angle), ring_radius * math.sin(angle)
        pz = py * math.sin(tilt)
        py = py * math.cos(tilt)
        path.append((x + px, y + py, center_z + pz))
    path = np.array(path)
    section = lens_section(tube_count, 2 * tube, 2 * tube * 1.6, 0, 4)
    rings = sweep(mesh, GOLD, path, [section] * len(path), np.array([0.0, 0.0, 1.0]))
    for index in range(3):
        angle = 2 * math.pi * index / 3 + 0.5
        outer = np.array([x + ring_radius * math.cos(angle), y + ring_radius * math.sin(angle) * math.cos(tilt),
                          center_z + ring_radius * math.sin(angle) * math.sin(tilt)])
        inner = np.array([x + 70 * math.cos(angle), y + 70 * math.sin(angle), center_z - 40])
        middle = (outer + inner) / 2 + np.array([0, 0, -50])
        blade_path = np.array([inner * (1 - t) ** 2 + 2 * middle * t * (1 - t) + outer * t * t for t in np.linspace(0, 1, 14 if detail else 5)])
        levels = np.linspace(0, 1, len(blade_path))
        sections = [lens_section(10, 30 - 18 * level, 7, 0, 4) for level in levels]
        blade_path, sections = round_end_rings(blade_path, sections, np.array([0.0, 0.0, 1.0]), 4.0, 2 if detail else 1)
        sweep(mesh, GOLD_DARK, blade_path, sections, np.array([0.0, 0.0, 1.0]), True, True)
    props.caster(rings.reshape(-1, 3))
    return mesh


# ================================================================ текстуры

def _noise(size, beta, seed):
    """бесшовный шум со спектром 1/f^beta (FFT: периодичен по краям)."""
    local = np.random.default_rng(seed)
    white = local.normal(0, 1, (size, size))
    freq = np.fft.fftfreq(size)
    radius = np.hypot(freq[None, :], freq[:, None])
    radius[0, 0] = 1
    field = np.real(np.fft.ifft2(np.fft.fft2(white) / radius ** beta))
    field -= field.min()
    return field / (field.max() or 1)


def _stretched_noise(size, seed, stretch=12.0):
    """шлифовка: шум, вытянутый вдоль u (бесшовный)."""
    local = np.random.default_rng(seed)
    white = local.normal(0, 1, (size, size))
    fx = np.fft.fftfreq(size)[None, :]
    fy = np.fft.fftfreq(size)[:, None]
    radius = np.hypot(fx * stretch, fy)
    radius[0, 0] = 1
    field = np.real(np.fft.ifft2(np.fft.fft2(white) / radius ** 0.9))
    field -= field.mean()
    return field / (np.abs(field).max() or 1)


def _cells(size, count, seed):
    """бесшовные ячейки Вороного: расстояния до ближайшего и второго центров, номер ячейки."""
    from scipy.spatial import cKDTree
    local = np.random.default_rng(seed)
    seeds = local.random((count, 2)) * size
    tiled = np.concatenate([seeds + np.array([dx, dy]) * size for dx in (-1, 0, 1) for dy in (-1, 0, 1)])
    coords = np.arange(size) + 0.5
    px, py = np.meshgrid(coords, coords)
    distances, indices = cKDTree(tiled).query(np.column_stack([px.ravel(), py.ravel()]), k=2)
    return distances[:, 0].reshape(size, size), distances[:, 1].reshape(size, size), (indices[:, 0] % count).reshape(size, size)


def _shade(height, strength, light=(-0.55, -0.75)):
    """освещение рельефа высот (наклон к свету): множитель около 1."""
    gradient_y = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) / 2
    gradient_x = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) / 2
    return 1 + strength * (gradient_x * light[0] + gradient_y * light[1])


def _engrave(base, distance, width, depth, light=(-0.6, -0.8), grime=None):
    """резной желобок по полю расстояний: тёмное дно (с грязью), светлая и тёмная кромки."""
    inside = np.clip(1 - np.abs(distance) / width, 0, 1)
    gradient_y, gradient_x = np.gradient(distance)
    shade = (gradient_x * light[0] + gradient_y * light[1]) * np.sign(distance)
    edge = np.clip(1 - np.abs(np.abs(distance) - width) / 1.6, 0, 1)
    result = base * (1 - depth * inside[..., None])
    if grime is not None:
        result = result * (1 - inside[..., None] * 0.35) + np.array(grime) * inside[..., None] * 0.35
    result = result + (edge * np.clip(shade, -1, 1))[..., None] * 38
    return result


def _wrapped_distance_to_curves(px, py, size, curves):
    """расстояние до набора дуг окружностей (cx, cy, r, от, до) с учётом повтора текстуры."""
    distance = np.full(px.shape, 1e9)
    for cx, cy, radius, start, end in curves:
        for dx in (-size, 0, size):
            for dy in (-size, 0, size):
                ox, oy = px - (cx + dx), py - (cy + dy)
                angle = np.arctan2(oy, ox)
                span = (end - start) % (2 * math.pi)
                relative = (angle - start) % (2 * math.pi)
                on_arc = relative <= span
                ring = np.abs(np.hypot(ox, oy) - radius)
                ends = np.minimum(np.hypot(ox - radius * math.cos(start), oy - radius * math.sin(start)),
                                  np.hypot(ox - radius * math.cos(end), oy - radius * math.sin(end)))
                distance = np.minimum(distance, np.where(on_arc, ring, ends))
    return distance


def _stadium_distance(px, py, cx, cy, half_length, radius, vertical):
    if vertical:
        px, py, cx, cy = py, px, cy, cx
    dx = np.abs(px - cx) - half_length
    dx = np.maximum(dx, 0)
    return np.hypot(dx, py - cy) - radius


def tex_tiles(size=1024):
    """плитка пола: повтор 256 единиц — четыре плиты 128, в каждой каплевидный желобок
    (по очереди вдоль и поперёк), на стыках ромбы тёмного золота. Плиты чуть разного тона,
    пыль в желобках, потёртости, мелкие сколы по углам."""
    coords = np.arange(size) + 0.5
    px, py = np.meshgrid(coords, coords)
    plate = size / 2
    noise = _noise(size, 1.6, 501)[..., None]
    grain = _noise(size, 0.5, 502)[..., None]
    wear = _noise(size, 2.4, 503)[..., None]
    tone = np.array([0.97, 1.03, 1.0, 0.95])[((py // plate) * 2 + px // plate).astype(int)][..., None]
    base = np.array([214, 186, 128])[None, None] * (0.84 + 0.2 * noise) * tone + (grain - 0.5) * 20
    base = base * (0.94 + 0.08 * wear)
    # камень: мелкие поры и прожилки
    pores = _noise(size, 0.15, 504) > 0.93
    base[pores] *= 0.86
    near, second, _ = _cells(size, 180, 505)
    base *= _shade(-np.clip(1 - near / 26, 0, 1) * 6, 0.03)[..., None]
    local_x, local_y = px % plate, py % plate
    joints = np.minimum(np.minimum(local_x, plate - local_x), np.minimum(local_y, plate - local_y))
    dust = np.array([150, 120, 96])
    joint_inside = np.clip(1 - joints / 3.4, 0, 1)[..., None]
    base = base * (1 - 0.5 * joint_inside) + dust * joint_inside * 0.2
    base = base + (np.clip(1 - np.abs(joints - 5.0) / 2.0, 0, 1) * 16)[..., None]
    distance = np.full(px.shape, 1e9)
    for row in range(2):
        for col in range(2):
            vertical = (row + col) % 2 == 1
            cx, cy = col * plate + plate / 2, row * plate + plate / 2
            distance = np.minimum(distance, np.abs(_stadium_distance(px, py, cx, cy, plate * 0.2, plate * 0.18, vertical)))
            distance = np.minimum(distance, np.abs(_stadium_distance(px, py, cx, cy, plate * 0.2, plate * 0.09, vertical)))
    base = _engrave(base, distance, 4.4, 0.36, grime=(168, 140, 104))
    for cx in (0, plate, size):
        for cy in (0, plate, size):
            diamond = np.abs(px - cx) + np.abs(py - cy)
            inlay = diamond < plate * 0.11
            base[inlay] = base[inlay] * 0.55 + np.array([150, 104, 44]) * 0.45
            base = _engrave(base, diamond - plate * 0.11, 3.0, 0.25)
    # сколы по углам плит и царапины
    local = np.random.default_rng(506)
    for _ in range(14):
        cx, cy = local.choice([0, plate, size]) + local.normal(0, 10), local.choice([0, plate, size]) + local.normal(0, 10)
        chip = np.hypot(px - cx, py - cy) < local.uniform(4, 9)
        base[chip] *= 0.8
    for _ in range(110):
        x0, y0 = local.random(2) * size
        angle, length = local.uniform(0, math.pi), local.uniform(20, 90)
        t = np.clip(((px - x0) * math.cos(angle) + (py - y0) * math.sin(angle)) / length, 0, 1)
        line = np.hypot(px - x0 - t * length * math.cos(angle), py - y0 - t * length * math.sin(angle)) < 0.7
        base[line] = base[line] * 0.9 + 18
    # 05.12.2026, ветхость: затёртые места, пятна, мелкие трещинки в плитах
    stains = np.clip((_noise(size, 2.2, 507) - 0.55) * 2.5, 0, 1)
    base = base * (1 - 0.22 * stains[..., None]) + np.array([110, 84, 64]) * 0.22 * stains[..., None]
    for _ in range(16):
        point = local.random(2) * size
        angle = local.uniform(0, 2 * math.pi)
        for step in range(int(local.integers(10, 40))):
            angle += local.normal(0, 0.35)
            nxt = point + 2.5 * np.array([math.cos(angle), math.sin(angle)])
            t = np.clip(((px - point[0]) * (nxt[0] - point[0]) + (py - point[1]) * (nxt[1] - point[1])) / 6.25, 0, 1)
            near = np.hypot(px - point[0] - t * (nxt[0] - point[0]), py - point[1] - t * (nxt[1] - point[1])) < 0.6
            base[near] *= 0.62
            point = nxt % size
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def tex_gold(seed, color=(236, 216, 72), size=1024):   # зелени больше: под фиолетовым светом остаётся золотом
    """золото, слегка матовое: чеканка (мелкие ячейки с наклоном), шлифовка вдоль, крупные
    пятна тона, изогнутые швы панелей с тёмной грязью, резные дуги-узоры, царапины."""
    coords = np.arange(size) + 0.5
    px, py = np.meshgrid(coords, coords)
    tone = _noise(size, 2.3, seed)
    base = np.array(color, dtype=float)[None, None] * (0.80 + 0.32 * tone[..., None])
    # чеканка: ямки по ячейкам
    near, second, cell = _cells(size, 1400, seed + 3)
    dimple = -np.clip(1 - near / 15, 0, 1) ** 2 * 3.0
    base *= _shade(dimple, 0.11)[..., None]
    cell_tone = np.random.default_rng(seed + 4).normal(0, 0.03, 1400)[cell]
    base *= (1 + cell_tone)[..., None]
    # шлифовка
    brushed = _stretched_noise(size, seed + 1)
    base += (brushed * 16)[..., None] * np.array([1.0, 0.92, 0.6])
    # крупные светлые и тёмные пятна (неравномерный блеск, налёт)
    patches = _noise(size, 2.6, seed + 5)
    base = base * (0.9 + 0.2 * patches[..., None])
    base += np.clip(tone - 0.72, 0, 1)[..., None] * 140 * np.array([1.0, 0.92, 0.62])
    # швы панелей: синусоиды, в желобке грязь
    distance = np.full(px.shape, 1e9)
    for frequency, phase, step in ((1, 0.3, size / 2), (1, 2.9, size)):
        wave = py - (step / 2 + size * 0.08 * np.sin(px / size * 2 * np.pi * frequency + phase))
        distance = np.minimum(distance, np.abs((wave + step / 2) % step - step / 2))
    base = _engrave(base, distance, 3.2, 0.42, grime=(70, 54, 26))
    # резные узоры: дуги
    local = np.random.default_rng(seed + 6)
    curves = []
    for _ in range(10):
        cx, cy = local.random(2) * size
        radius = local.uniform(size * 0.03, size * 0.09)
        start = local.uniform(0, 2 * math.pi)
        curves.append((cx, cy, radius, start, start + local.uniform(1.2, 3.6)))
    ornament = _wrapped_distance_to_curves(px, py, size, curves)
    base = _engrave(base, ornament, 2.2, 0.3, grime=(90, 70, 34))
    # царапины
    for _ in range(140):
        x0, y0 = local.random(2) * size
        angle, length = local.normal(0, 0.35), local.uniform(12, 90)
        t = np.clip(((px - x0) * math.cos(angle) + (py - y0) * math.sin(angle)) / length, 0, 1)
        line = np.hypot(px - x0 - t * length * math.cos(angle), py - y0 - t * length * math.sin(angle)) < 0.6
        base[line] = base[line] * 0.85 + np.array([60, 52, 30])
    # 05.12.2026, ветхость: налёт (тёмная патина пятнами, гуще в низинах шума), потёртые до
    # блеска места и точечные раковины
    patina = np.clip((_noise(size, 2.4, seed + 7) - 0.48) * 3.2, 0, 1) * np.clip(_noise(size, 1.2, seed + 8) * 1.6, 0, 1)
    base = base * (1 - 0.55 * patina[..., None]) + np.array([46, 40, 24]) * 0.55 * patina[..., None]
    rubbed = np.clip((_noise(size, 2.0, seed + 9) - 0.7) * 4, 0, 1)
    base = base + rubbed[..., None] * np.array([40, 34, 12])
    pits = _noise(size, 0.2, seed + 10) > 0.975
    base[pits] *= 0.55
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def tex_ivory(seed, size=1024):
    """светлый камень: тёплый, тонкие прожилки, швы плит, потёки и пятна выветривания."""
    coords = np.arange(size) + 0.5
    px, py = np.meshgrid(coords, coords)
    noise = _noise(size, 1.8, seed)
    warp = _noise(size, 2.0, seed + 1) * 40
    veins = np.abs(np.sin((px + py * 0.6 + warp * 6) / 38))
    base = np.array([232, 214, 188])[None, None] * (0.88 + 0.14 * noise[..., None])
    base = base * (1 - 0.1 * np.clip(1 - veins / 0.08, 0, 1))[..., None]
    grain = _noise(size, 0.4, seed + 2)
    base += ((grain - 0.5) * 18)[..., None]
    # потёки вниз (по v) и пятна
    streaks = _stretched_noise(size, seed + 3, stretch=0.08)
    base *= (1 - 0.07 * np.clip(streaks, 0, 1))[..., None]
    stains = _noise(size, 2.5, seed + 4)
    base = base * (1 - 0.12 * np.clip(stains - 0.55, 0, 1)[..., None] * 2)
    joints_y = np.abs((py + size / 8) % (size / 4) - size / 8)
    joints_x = np.abs((px + (py // (size / 4)) % 2 * size / 4 + size / 4) % (size / 2) - size / 4)
    joint = np.minimum(joints_y, joints_x)
    base = _engrave(base, joint, 2.6, 0.3, grime=(150, 130, 110))
    # 05.12.2026, ветхость: тёмные потёки от швов вниз, выщербины, бурые пятна
    drip = np.clip(1 - joints_y / 3.0, 0, 1)
    patchy = np.clip(_noise(size, 1.0, seed + 5) * 2 - 0.6, 0, 1)
    for shift in range(1, 40, 3):
        base *= (1 - 0.012 * np.roll(drip, shift, axis=0) * patchy)[..., None]
    local = np.random.default_rng(seed + 6)
    for _ in range(70):
        cx, cy = local.random(2) * size
        spot = np.hypot(px - cx, py - cy) < local.uniform(2, 7)
        base[spot] = base[spot] * 0.72 + np.array([60, 50, 40]) * 0.28
    blotch = np.clip((_noise(size, 2.6, seed + 7) - 0.6) * 3, 0, 1)
    base = base * (1 - 0.25 * blotch[..., None]) + np.array([120, 96, 70]) * 0.25 * blotch[..., None]
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def tex_enamel(size=512):
    """эмаль панелей: глубокий зелёно-бирюзовый, облачные разводы, золотые искры."""
    tone = _noise(size, 2.2, 541)
    cloud = _noise(size, 1.4, 542)
    base = np.array([24, 96, 92])[None, None] * (0.75 + 0.5 * tone[..., None]) + (cloud[..., None] - 0.5) * np.array([10, 30, 26])
    flecks = _noise(size, 0.1, 543) > 0.985
    base[flecks] = base[flecks] * 0.4 + np.array([220, 190, 90]) * 0.6
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def tex_gem(size=256):
    """голубой овал: светится, переливы от бирюзового к белому."""
    tone = _noise(size, 1.8, 551)
    sparkle = _noise(size, 0.5, 552)
    mix = np.clip(0.35 + 0.6 * tone + 0.25 * (sparkle - 0.5), 0, 1)[..., None]
    low, high = np.array([30, 140, 255]), np.array([200, 245, 255])
    return Image.fromarray(np.clip(low * (1 - mix) + high * mix, 0, 255).astype(np.uint8))


def tex_wall(size=1024):
    """стена террасы (повтор 128 единиц): камень, золотая полоса у верхнего края террасы
    (z 64-72 — доли 0,44-0,5 высоты) и бронзовая у земли (z 24-32 — 0,75-0,81)."""
    image = np.array(tex_ivory(531, size)).astype(float)
    rows = (np.arange(size) + 0.5) / size
    gold = np.array(tex_gold(533, size=size)).astype(float)
    dark = np.array(tex_gold(534, (166, 136, 50), size=size)).astype(float)
    for low, high, source in ((0.43, 0.5, gold), (0.745, 0.815, dark)):
        mask = (rows >= low) & (rows < high)
        image[mask] = source[mask]
        for edge in (low, high):
            row = int(edge * size)
            image[max(0, row - 2):row + 2] *= 0.62
    # грязь у земли: ниже бронзовой полосы темнее
    ground = np.clip((rows - 0.82) / 0.18, 0, 1)[:, None, None]
    image = image * (1 - 0.25 * ground)
    return Image.fromarray(np.clip(image, 0, 255).astype(np.uint8))


def tex_glow(width=64, length=256):
    """05.12.2026: неоновая трубка (по образцу неоновых линий): поперёк (s, ширина картинки) -
    белая сердцевина, голубое свечение и фиолетово-синий ореол к краям полосы; вдоль (t, одна
    трубка на GLOW_ALONG единиц) - ровная яркость с лёгкой рябью люминофора, у концов трубки
    электроды: короткий тёмный стык и яркий ободок перед ним."""
    across = (np.arange(width) + 0.5) / width * 2 - 1
    along = (np.arange(length) + 0.5) / length
    distance = np.abs(across)[None, :]
    core = np.exp(-(distance / 0.16) ** 2)
    glow = np.exp(-(distance / 0.48) ** 2)
    halo = 1 - 0.55 * distance ** 2          # к краю полосы ореол слабее, но не чёрный
    ripple = 1 + 0.06 * (_noise(length, 1.2, 571)[:, :1] - 0.5) * 2
    ends = np.minimum(along, 1 - along)[:, None]
    joint = np.clip(ends / 0.025, 0, 1) ** 1.5
    cap = np.exp(-((ends - 0.04) / 0.012) ** 2) * 0.35
    white, cyan, violet = np.array([235, 250, 255]), np.array([70, 200, 255]), np.array([80, 70, 220])
    color = (white * core[..., None] + cyan * (glow - core * 0.6).clip(0)[..., None] * 0.95
             + violet * (halo - glow * 0.7).clip(0)[..., None] * 0.75)
    color = color * (ripple * joint + cap)[..., None] + np.array([18, 12, 40]) * (1 - joint)[..., None]
    return Image.fromarray(np.clip(color, 0, 255).astype(np.uint8))


def tex_crystal(size=256):
    """кристалл: плоские грани (ячейки Вороного) разной яркости, светлые рёбра."""
    near, second, cell = _cells(size, 40, 551)
    local = np.random.default_rng(551)
    coords = np.arange(size) + 0.5
    px, py = np.meshgrid(coords, coords)
    edge = second - near
    brightness = local.random(40)[cell]
    gradient = (px / size * 0.4 + py / size * 0.2)
    mix = np.clip(0.25 + 0.6 * brightness + gradient * 0.3, 0, 1)[..., None]
    low, high = np.array([30, 120, 220]), np.array([190, 240, 255])
    base = low * (1 - mix) + high * mix
    base = base + (np.clip(1 - edge / 2.5, 0, 1) * 110)[..., None]
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def tex_haze(size=128):
    """дымка вокруг кристаллов: мягкое голубое пятно (сложение), к краю в ноль."""
    coords = (np.arange(size) + 0.5) / size * 2 - 1
    px, py = np.meshgrid(coords, coords)
    radius = np.hypot(px, py)
    glow = np.clip(1 - radius, 0, 1) ** 2.2
    wisps = _noise(size, 1.6, 561)
    glow = glow * (0.75 + 0.5 * wisps)
    color = np.array([80, 170, 255]) * glow[..., None] * 0.9
    return Image.fromarray(np.clip(color, 0, 255).astype(np.uint8))


def tex_env(suns, size=512, dark=False):
    """карта отблеска для tcGen environmentUp (renderer/tr_shade_calc.c): парабола верхней
    полусферы — зенит в середине, горизонт на радиусе 0,38, ниже — отражённая земля.
    suns: (направление к солнцу, цвет, яркость, ширина пятна в радианах). Сложение с цветом
    поверхности (GL_DST_COLOR GL_ONE): тёмное — отблеска нет, светлое — блик."""
    coords = (np.arange(size) + 0.5) / size
    s, t = np.meshgrid(coords, coords)
    gx, gy = (s - 0.5) / 0.38, (0.5 - t) / 0.38
    rho2 = gx * gx + gy * gy
    # обратная парабола: r = (2g, 1 - g^2) / (1 + g^2) для направлений выше горизонта
    z = (1 - rho2) / (1 + rho2)
    x = 2 * gx / (1 + rho2)
    y = 2 * gy / (1 + rho2)
    direction = np.stack([x, y, z], axis=-1)
    above = rho2 <= 1
    sky_low, sky_high = np.array([0.34, 0.22, 0.40]), np.array([0.12, 0.08, 0.18])
    up = np.clip(z, 0, 1)[..., None]
    color = sky_low * (1 - up ** 0.6) + sky_high * up ** 0.6
    # горизонт светится туманом
    color += np.array([0.34, 0.16, 0.44]) * np.clip(1 - z / 0.16, 0, 1)[..., None] * above[..., None]
    if dark:                    # только пятна солнц (яркий блик)
        color = np.zeros_like(color)
    for sun, sun_color, strength, width in suns:
        sun = np.asarray(sun, dtype=float) / np.linalg.norm(sun)
        closeness = np.clip(direction @ sun, -1, 1)
        angle = np.arccos(closeness)
        spot = strength * (np.exp(-(angle / width) ** 2) + 0.35 * np.exp(-(angle / (width * 3)) ** 2))
        color += np.array(sun_color)[None, None] * spot[..., None]
    ground = np.zeros(3) if dark else np.array([0.10, 0.07, 0.10])
    color = np.where(above[..., None], color, ground)
    return Image.fromarray(np.clip(color * 255, 0, 255).astype(np.uint8))


def tex_amber(size=512):
    """излом золота: золотистые кристаллы (по образцу) — грани-ячейки разной яркости, светлые
    блики на рёбрах, тёмные щели между гранями, косые полосы просвета."""
    near, second, cell = _cells(size, 90, 571)
    local = np.random.default_rng(571)
    coords = np.arange(size) + 0.5
    px, py = np.meshgrid(coords, coords)
    tone = local.random(90)[cell]
    slope = local.normal(0, 1, (90, 2))[cell]
    gradient = (slope[..., 0] * px + slope[..., 1] * py) / size * 2
    light = np.clip(0.35 + 0.55 * tone + 0.25 * np.sin(gradient * 3), 0, 1)[..., None]
    dark, gold, pale = np.array([70, 48, 12]), np.array([235, 180, 30]), np.array([255, 246, 200])
    base = dark * (1 - light) + gold * light
    base = base * (1 - np.clip(light - 0.8, 0, 1) * 2) + pale * np.clip(light - 0.8, 0, 1) * 2
    edge = second - near
    base = base * (1 - 0.6 * np.clip(1 - edge / 1.8, 0, 1))[..., None]           # щели
    base = base + (np.clip(1 - np.abs(edge - 3.2) / 1.2, 0, 1) * 90)[..., None]  # блик у ребра
    streak = np.clip(np.sin((px * 0.7 + py) / 9 + _noise(size, 1.8, 572) * 6) - 0.85, 0, 1) * 6
    base = base + streak[..., None] * np.array([60, 50, 20])
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def tex_crystal_dark(size=256):
    """погасший кристалл (05.12.2026: прозрачно-серый, шейдер - make_map_spires.glass): светло-серые
    грани с лёгким сиреневым оттенком, светлые рёбра; прозрачность задаёт шейдер."""
    near, second, cell = _cells(size, 40, 581)
    local = np.random.default_rng(581)
    tone = local.random(40)[cell][..., None]
    base = np.array([150, 150, 162]) * (0.72 + 0.4 * tone) + _noise(size, 1.6, 582)[..., None] * np.array([16, 16, 20])
    base = base + (np.clip(1 - (second - near) / 2.2, 0, 1) * 70)[..., None]
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def tex_gem_dark(size=256):
    """погасший овал: глубокий тёмно-синий с мутными разводами."""
    tone = _noise(size, 1.8, 591)
    base = np.array([18, 34, 66])[None, None] * (0.7 + 0.6 * tone[..., None])
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def tex_crack(seed, size=512):
    """трещины для пола (умножение: белое — без изменений): ломаные с ветвлением, к краю
    картинки сходят на нет; у развилок выщербины. Один пиксель — полединицы."""
    from PIL import ImageDraw
    scale = 2
    image = Image.new('L', (size * scale, size * scale), 255)
    draw = ImageDraw.Draw(image)
    local = np.random.default_rng(seed)

    def crack(point, angle, length, width, depth):
        steps = int(length / 6)
        for step in range(steps):
            angle += local.normal(0, 0.28)
            nxt = point + 6 * scale * np.array([math.cos(angle), math.sin(angle)])
            share = 1 - step / max(steps, 1)
            line_width = max(1, int(width * scale * (0.35 + 0.65 * share)))
            draw.line([tuple(point), tuple(nxt)], fill=int(228 - 20 * share), width=line_width + 2 * scale)   # пыль по краям
            draw.line([tuple(point), tuple(nxt)], fill=int(60 + 70 * (1 - share)), width=line_width)
            if depth < 2 and local.random() < 0.035:
                crack(nxt.copy(), angle + local.choice([-1, 1]) * local.uniform(0.5, 1.1), length * local.uniform(0.3, 0.55),
                      width * 0.6, depth + 1)
                if local.random() < 0.4:            # выщербина у развилки
                    spot = nxt + local.normal(0, 2, 2)
                    radius = local.uniform(4, 9) * scale
                    corners = [tuple(spot + radius * local.uniform(0.6, 1.2) * np.array([math.cos(turn), math.sin(turn)]))
                               for turn in np.sort(local.uniform(0, 2 * math.pi, 6))]
                    draw.polygon(corners, fill=168)
            point = nxt

    for _ in range(int(local.integers(2, 4))):
        start = np.array([local.uniform(0.25, 0.75), local.uniform(0.25, 0.75)]) * size * scale
        angle = local.uniform(0, 2 * math.pi)
        crack(start.copy(), angle, local.uniform(160, 300), local.uniform(2.0, 3.2), 0)
        crack(start.copy(), angle + math.pi + local.normal(0, 0.3), local.uniform(100, 220), local.uniform(1.6, 2.6), 0)
    image = image.resize((size, size), Image.LANCZOS)
    values = np.array(image).astype(float) / 255
    coords = (np.arange(size) + 0.5) / size
    edge = np.minimum(np.minimum(coords[None, :], 1 - coords[None, :]), np.minimum(coords[:, None], 1 - coords[:, None]))
    fade = np.clip(edge / 0.12, 0, 1)
    values = 1 - (1 - values) * fade
    return Image.fromarray(np.clip(values * 255, 0, 255).astype(np.uint8)).convert('RGB')
