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
props.TILE.update({GOLD: 192, GOLD_DARK: 128, IVORY: 160, GLOW: 32, CRYSTAL: 64, ENAMEL: 96, GEM: 48})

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


def loft(mesh, material, rings, closed=True, cap_start=False, cap_end=False, band_materials=None):
    """поверхность по кольцам (R, N, 3). Кольца обходят сечение против часовой стрелки,
    если смотреть по направлению протяжки назад (наружная нормаль = вдоль кольца × вдоль протяжки).
    band_materials — материал каждой полосы между соседними кольцами (иначе material);
    нормали считаются по всей сетке, поэтому на стыке материалов излома нет."""
    rings = np.asarray(rings, dtype=float)
    count_rings, count_points = rings.shape[:2]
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


def sweep(mesh, material, path, sections, side_hint, cap_start=False, cap_end=False):
    """сечения sections[i] (N, 2) в осях (W, N) рамки протягиваются вдоль path."""
    _, sides, normals = frames_along(path, side_hint)
    rings = []
    for index, center in enumerate(path):
        section = sections[index]
        rings.append(center + section[:, :1] * sides[index] + section[:, 1:2] * normals[index])
    loft(mesh, material, np.array(rings), True, cap_start, cap_end)
    return np.array(rings)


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


def ellipsoid_cap(mesh, material, center, axes, radii, detail=True, full=False):
    """половина эллипсоида (или весь при full) по осям axes = (A, B, C): выпуклость по C."""
    center = np.asarray(center, dtype=float)
    axis_a, axis_b, axis_c = (np.asarray(axis, dtype=float) for axis in axes)
    if np.cross(axis_a, axis_b) @ axis_c < 0:        # левая тройка: обход граней был бы внутрь
        axis_b = -axis_b
    around = 16 if detail else 8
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


def bipyramid(mesh, material, center, radius, half_height_top, half_height_bottom, sides=6, turn=0.0):
    """кристалл: две пирамиды основаниями друг к другу, грани плоские."""
    cx, cy, cz = center
    ring = [(cx + radius * math.cos(turn + 2 * math.pi * index / sides), cy + radius * math.sin(turn + 2 * math.pi * index / sides), cz)
            for index in range(sides)]
    top = (cx, cy, cz + half_height_top)
    bottom = (cx, cy, cz - half_height_bottom)
    for index in range(sides):
        first, second = np.array(ring[index]), np.array(ring[(index + 1) % sides])
        for apex, order in ((np.array(top), (0, 1, 2)), (np.array(bottom), (0, 2, 1))):
            points = [first, second, apex]
            points = [points[order[0]], points[order[1]], points[order[2]]]
            normal = np.cross(points[1] - points[0], points[2] - points[0])
            normal /= np.linalg.norm(normal)
            mesh.add(material, np.array(points), np.repeat(normal[None], 3, axis=0), [(0, 1, 2)])
    props.caster(ring + [top, bottom])


def crystal_with_haze(mesh, center, radius, top, bottom, sides, turn, haze_scale=2.6):
    bipyramid(mesh, CRYSTAL, center, radius, top, bottom, sides, turn)
    if not props._caster_pause[0]:          # только у ближней детализации
        HAZE.append((center[0], center[1], center[2], (top + bottom) / 2 * haze_scale))


def gem(mesh, center, along, across, out, length, width, detail=True):
    """голубой овал в золотой оправе: выпуклая линза по out."""
    ellipsoid_cap(mesh, GOLD_DARK, center - out * 0.5, (along, across, out), (length * 1.28, width * 1.32, 3.2), detail)
    ellipsoid_cap(mesh, GEM, center + out * 0.4, (along, across, out), (length, width, 4.6), detail)
    if not props._caster_pause[0]:
        GEM_LIGHTS.append(tuple(center + out * 14))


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


def nexus(x, y, base_z, radius, height, claws, turn_degrees, style_index, detail=True):
    """массивное здание; возвращает (сетка, (точки столкновений по частям, высота верха ядра))."""
    style = NEXUS_STYLES[style_index]
    mesh = props.Mesh()
    turn = math.radians(turn_degrees)
    per_corner = 6 if detail else 2
    fillet = max(3.0, radius * 0.02)

    def section_of(r):
        return rounded_ngon(claws, r, 0.34, per_corner, turn)

    # ---- цоколь: тёмное золото по бокам, светлый камень сверху
    core_base = style['tiers'][0][1] * radius
    plinth_profile = round_profile([(radius * 1.04, base_z - 6), (radius * 1.04, base_z + PLINTH - 6), (radius * 1.0, base_z + PLINTH),
                                    (core_base * 1.02, base_z + PLINTH)], fillet * 1.6, 3 if detail else 1)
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
        gem(mesh, center + out * 3.6, up, side, out, panel_height * 0.26, panel_width * 0.13, detail)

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
        rings = sweep(mesh, GOLD, path, sections, side, False, True)
        _, sides, normals = frames_along(path, side)
        sign = np.sign(np.einsum('ij,j->i', normals, radial))
        sign[sign == 0] = 1
        normals = normals * sign[:, None]
        for low, high in ((0, claw_count // 3 + 1), (claw_count // 3, 2 * claw_count // 3 + 1), (2 * claw_count // 3, claw_count)):
            props.caster(rings[low:high].reshape(-1, 3))
        # голубой овал на внешней стороне у основания
        index = int(claw_count * 0.17)
        depth = claw_depth(radius, levels[index])
        width = claw_width(radius, levels[index])
        tangent = path[min(index + 1, claw_count - 1)] - path[max(index - 1, 0)]
        tangent /= np.linalg.norm(tangent)
        gem(mesh, path[index] + normals[index] * depth * 0.47, tangent, sides[index], normals[index], width * 0.5, width * 0.2, detail)
        # светящаяся полоса по наружному ребру
        if detail:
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
    crystal_with_haze(mesh, (x, y, crystal_z), radius * 0.13, radius * 0.36, radius * 0.26, 6 if detail else 4, turn)
    for shard in range(3):
        angle = turn + 0.5 + 2 * math.pi * shard / 3
        shard_center = (x + math.cos(angle) * radius * 0.30, y + math.sin(angle) * radius * 0.30, crystal_z - radius * 0.16)
        bipyramid(mesh, CRYSTAL, shard_center, radius * 0.035, radius * 0.10, radius * 0.07, 5 if detail else 3, angle)

    # столкновения: цоколь с низом ядра, лапы
    collision = [plinth_rings.reshape(-1, 3)]
    return mesh, (collision, top_z)


# ================================================================ шпиль

def spire(x, y, base_z, height, radius, variant, detail=True):
    """шпиль; возвращает (сетка, точки для столкновений нижней части)."""
    mesh = props.Mesh()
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
    loft(mesh, GOLD, rings, True, False, False)
    # цоколь тёмного золота: скруглённый край
    base_profile = round_profile([(1.22, base_z - 6), (1.22, base_z + 8), (1.08, base_z + 14), (0.98, base_z + 15)], 3.0, 3 if detail else 1)
    base_rings = []
    for scale, z in base_profile:
        section = lens_section(points_count, 2 * radius * scale * flare[0], 2 * radius * scale * width_ratio * flare[0], 0, 6, turn)
        base_rings.append(np.column_stack([x + section[:, 0], y + section[:, 1], np.full(points_count, z)]))
    loft(mesh, GOLD_DARK, np.array(base_rings), True, False, True)
    # светящиеся полосы по двум узким сторонам линзы
    if detail:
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
            top_index = int(rings_count * top_level)
            top_size = radius * profile[top_index] * flare[top_index]
            start = base_center + out * radius * 1.05 + np.array([0, 0, 6])
            control = base_center + out * radius * (2.3 if variant != 1 else 1.9) + np.array([0, 0, height * 0.22])
            end = rings[top_index].mean(axis=0) + out * top_size * 0.85
            blade_path = np.array([start * (1 - t) ** 2 + 2 * control * t * (1 - t) + end * t * t
                                   for t in np.linspace(0, 1, 16 if detail else 5)])
            levels = np.linspace(0, 1, len(blade_path))
            sections = [lens_section(10 if detail else 4, 8 - 3.5 * level, 32 - 23 * level, 0, 4) for level in levels]
            sweep(mesh, GOLD_DARK, blade_path, sections, across, True, True)
            props.caster(blade_path)
    # парящий кристалл у вздутых шпилей и клинков
    if variant in (0, 2):
        top_z = base_z + height * 0.82
        center = rings[int(rings_count * 0.82)].mean(axis=0)
        crystal_with_haze(mesh, (center[0], center[1], top_z + height * 0.16 + 24), radius * 0.42, radius * 0.9, radius * 0.6,
                          6 if detail else 4, turn)
    props.caster(rings[: rings_count // 2].reshape(-1, 3))
    props.caster(rings[rings_count // 2:].reshape(-1, 3))
    props.caster(np.array(base_rings).reshape(-1, 3))
    collision = rings[heights * height < 170].reshape(-1, 3)
    return mesh, collision


# ================================================================ арка

def arch_path(start, end, base_z, height, count):
    """стрельчатая кривая: вертикальные ноги, острая вершина."""
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    parameter = np.linspace(0, 1, count)
    parameter = 0.5 - 0.5 * np.cos(np.pi * parameter)
    lift = height * (1 - np.abs(2 * parameter - 1)) ** 0.55
    horizontal = start[None] + (end - start)[None] * parameter[:, None]
    return np.column_stack([horizontal, base_z + lift])


def arch(start, end, base_z, height, detail=True):
    """арка между ногами start и end; возвращает (сетка, списки точек столкновений)."""
    mesh = props.Mesh()
    count = 52 if detail else 16
    points_count = 16 if detail else 6
    path = arch_path(start, end, base_z, height, count)
    direction = np.array([end[0] - start[0], end[1] - start[1], 0.0])
    across = np.array([-direction[1], direction[0], 0.0]) / np.linalg.norm(direction)
    parameter = np.linspace(0, 1, count)
    middle = 1 - np.abs(2 * parameter - 1)
    sections = [lens_section(points_count, 38 - 17 * level, 31 - 14 * level, 0.05 if detail else 0, 4) for level in middle]
    rings = sweep(mesh, GOLD, path, sections, across)
    _, sides, normals = frames_along(path, across)
    center = np.array([(start[0] + end[0]) / 2, (start[1] + end[1]) / 2, base_z])
    outward = path - center
    sign = np.sign(np.einsum('ij,ij->i', outward, normals))
    sign[sign == 0] = 1
    if detail:
        rib_path = path + normals * (sign * (17 - 7 * middle))[:, None]
        rib_sections = [lens_section(8, 12 - 4 * level, 9, 0, 4) for level in middle]
        sweep(mesh, GOLD_DARK, rib_path, rib_sections, across)
        inner = []
        for index in range(int(count * 0.15), int(count * 0.85)):
            surface = path[index] - normals[index] * sign[index] * (15.5 - 7 * middle[index]) * 1.02
            inner.append([surface - across * 3, surface + across * 3])
        loft(mesh, GLOW, np.array(inner), closed=False)
    for foot in (start, end):
        plinth_profile = round_profile([(1.0, base_z - 6), (1.0, base_z + 14), (0.86, base_z + 22), (0.7, base_z + 24)], 3.0, 3 if detail else 1)
        plinth = []
        for scale, z in plinth_profile:
            section = lens_section(points_count, 60 * scale, 54 * scale, 0, 4, math.atan2(direction[1], direction[0]))
            plinth.append(np.column_stack([foot[0] + section[:, 0], foot[1] + section[:, 1], np.full(points_count, z)]))
        loft(mesh, GOLD_DARK, np.array(plinth), True, False, True)
        props.caster(np.array(plinth).reshape(-1, 3))
    apex = path[count // 2]
    crystal_with_haze(mesh, (apex[0], apex[1], apex[2] + 34), 11, 26, 16, 6 if detail else 4, math.atan2(direction[1], direction[0]), 2.4)
    collisions = []
    for first in range(0, count - 1, 6):
        piece = rings[first:first + 7].reshape(-1, 3)
        props.caster(piece)
        collisions.append(piece)
    return mesh, collisions


# ================================================================ купол

def dome(x, y, base_z, radius, height, detail=True):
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
                          (top_radius, drum_top + 19)], 3.5, 3 if detail else 1)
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
        drum_path = np.array([[x + out[0] * (radius + 5), y + out[1] * (radius + 5), z] for z in np.linspace(base_z + 20, drum_top - 2, 6 if detail else 2)])
        sweep(mesh, GOLD, drum_path, [rib_section] * len(drum_path), np.array([-out[1], out[0], 0.0]), True, True)
        if detail and index % 2 == 0:
            meridian = np.array([[x + out[0] * (top_radius * math.cos(phi) + 4), y + out[1] * (top_radius * math.cos(phi) + 4),
                                  drum_top + 19 + dome_height * math.sin(phi) + 3 * math.sin(phi)] for phi in np.linspace(0.02, math.pi / 2 - 0.12, 12)])
            sweep(mesh, GOLD_DARK, meridian, [rib_section * 0.7] * len(meridian), np.array([-out[1], out[0], 0.0]), True, True)
    finial_profile = round_profile([(12, drum_top + 19 + dome_height - 6), (9, drum_top + 19 + dome_height + 18), (2, drum_top + 19 + dome_height + 44)], 2.0, 2)
    revolve(mesh, x, y, finial_profile, section_of, [GOLD_DARK] * (len(finial_profile) - 1), True)
    crystal_with_haze(mesh, (x, y, drum_top + 19 + dome_height + 64), 10, 22, 14, 6 if detail else 4, 0.0)
    props.caster(drum_rings.reshape(-1, 3))
    props.caster(cap.reshape(-1, 3))
    return mesh, drum_top + 19, cap.reshape(-1, 3)


# ================================================================ пилон

def pylon(x, y, base_z, turn_degrees, detail=True):
    mesh = props.Mesh()
    points_count = 48 if detail else 12
    turn = math.radians(turn_degrees)
    lobes = 3 + int(abs(x * 3 + y * 5)) % 3                    # три, четыре или пять лепестков
    angles = np.linspace(0, 2 * math.pi, points_count, endpoint=False)
    petals = 0.74 + 0.26 * np.cos(lobes * (angles - turn))

    def section_of(r):
        return np.stack([np.cos(angles) * r * petals, np.sin(angles) * r * petals], axis=1)

    profile = round_profile([(50, base_z - 6), (50, base_z + 6), (47, base_z + 12), (42, base_z + 34), (32, base_z + 62), (35, base_z + 80),
                             (27, base_z + 88), (0.5, base_z + 90)], 3.5, 3 if detail else 1)
    materials = [GOLD_DARK if profile[index][1] < base_z + 10 else GOLD for index in range(len(profile) - 1)]
    rings = revolve(mesh, x, y, profile, section_of, materials)
    if detail:
        for index in range(lobes):
            angle = turn + 2 * math.pi * index / lobes
            out = np.array([math.cos(angle), math.sin(angle), 0.0])
            across = np.array([-out[1], out[0], 0.0])
            strip = []
            for z, radius in ((16, 46.5), (36, 42.2), (58, 34.4)):
                surface = np.array([x, y, base_z + z]) + out * radius * 1.012
                strip.append([surface - across * 3, surface + across * 3])
            loft(mesh, GLOW, np.array(strip), closed=False)
    crystal_with_haze(mesh, (x, y, base_z + 150), 24, 50, 36, 6 if detail else 4, turn)
    props.caster(rings.reshape(-1, 3))
    return mesh, rings.reshape(-1, 3)


# ================================================================ парапет

def wall(cx, cy, radius, start, end, base_z, height, detail=True):
    """парапет по дуге; возвращает (сетка, четырёхугольники столкновений по участкам)."""
    mesh = props.Mesh()
    span = (end - start) % 360 or 360
    count = max(3, int(span * radius * math.pi / 180 / (18 if detail else 60)) + 1)
    azimuths = np.radians(start + span * np.linspace(0, 1, count))
    path_points = np.column_stack([cx + radius * np.cos(azimuths), cy + radius * np.sin(azimuths)])
    up = np.array([0.0, 0.0, 1.0])
    body_height = height - 10
    # сечение в осях (W = вверх, N = наружу); углы скруглены
    body = round_polygon([[-6, -13], [body_height, -11], [body_height, 11], [-6, 13]], 3.0, 3 if detail else 1)
    path = np.column_stack([path_points, np.full(count, base_z)])
    sweep(mesh, IVORY, path, [body] * count, up, True, True)
    coping = round_polygon([[body_height - 2, -15], [body_height + 6, -16.5], [height, -9], [height, 9], [body_height + 6, 16.5],
                            [body_height - 2, 15]], 2.6, 3 if detail else 1)
    sweep(mesh, GOLD, path, [coping] * count, up, True, True)
    if detail:
        band = np.array([[body_height * 0.45, -11.7], [body_height * 0.45 + 6, -11.5], [body_height * 0.45 + 6, 11.5],
                         [body_height * 0.45, 11.7]], dtype=float)
        sweep(mesh, GLOW, path, [band] * count, up, False, False)
    quads = []
    for index in range(count - 1):
        first, second = path_points[index], path_points[index + 1]
        tangent = (second - first) / np.linalg.norm(second - first)
        normal = np.array([-tangent[1], tangent[0]])
        quad = [first - normal * 12, second - normal * 12, second + normal * 12, first + normal * 12]
        quads.append(quad)
        props.caster([(px, py, base_z - 4) for px, py in quad] + [(px, py, base_z + height) for px, py in quad])
    return mesh, quads


# ================================================================ кристалл над центром

def great_crystal(x, y, center_z, detail=True):
    mesh = props.Mesh()
    crystal_with_haze(mesh, (x, y, center_z), 58, 150, 120, 8 if detail else 6, 0.2, 2.0)
    bipyramid(mesh, CRYSTAL, (x + 70, y - 30, center_z - 60), 16, 40, 30, 6, 0.9)
    bipyramid(mesh, CRYSTAL, (x - 64, y + 44, center_z - 40), 14, 34, 26, 6, 0.4)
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
    for _ in range(60):
        x0, y0 = local.random(2) * size
        angle, length = local.uniform(0, math.pi), local.uniform(20, 80)
        t = np.clip(((px - x0) * math.cos(angle) + (py - y0) * math.sin(angle)) / length, 0, 1)
        line = np.hypot(px - x0 - t * length * math.cos(angle), py - y0 - t * length * math.sin(angle)) < 0.7
        base[line] = base[line] * 0.9 + 18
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
    for _ in range(90):
        x0, y0 = local.random(2) * size
        angle, length = local.normal(0, 0.35), local.uniform(12, 70)
        t = np.clip(((px - x0) * math.cos(angle) + (py - y0) * math.sin(angle)) / length, 0, 1)
        line = np.hypot(px - x0 - t * length * math.cos(angle), py - y0 - t * length * math.sin(angle)) < 0.6
        base[line] = base[line] * 0.85 + np.array([60, 52, 30])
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


def tex_glow(size=128):
    coords = (np.arange(size) + 0.5) / size
    px, py = np.meshgrid(coords, coords)
    core = np.clip(1 - np.abs(np.sin(py * np.pi * 4)) * 0.4, 0, 1)
    base = np.array([110, 214, 255])[None, None] * (0.75 + 0.25 * core[..., None])
    base = base + (np.clip(core - 0.85, 0, 1) * 600)[..., None]
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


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
