"""Золотые постройки и текстуры карты «Золотые шпили» (wk_spires), 05.12.2026.

Подключается из make_map_spires.py. Постройки — сетки make_props.Mesh (MD3, misc_model):
q3map освещает их по вершинам. Формы свободные: сечения протягиваются вдоль высоты или
кривой (loft, sweep), радиус и форма сечения меняются плавно.

  spire     шпиль: сечение-линза с желобками, вздутие у основания или «рог», сужение к
            острию, светящиеся полосы по желобкам, у некоторых — парящий кристалл
  arch      стрельчатая арка: две ноги и острый верх одной кривой, сечение тоньше к верху,
            наружное ребро, светящаяся полоса по внутренней стороне, кристалл над вершиной
  dome      купол: барабан из светлого камня с золотыми рёбрами и светящимся поясом,
            золотая чаша с меридианными рёбрами, шпиль с кристаллом
  pylon     пилон-укрытие: трёхлепестковое золотое основание и парящий над ним кристалл
  wall      парапет по дуге: тело из светлого камня, золотой карниз
  crystal   большой парящий кристалл над центром с золотым кольцом и тремя лопастями

Материалы (текстуры textures/walker/<имя>): sp_gold, sp_gold_dark, sp_ivory — освещаются;
sp_glow, sp_crystal — светятся сами (шейдер без освещения, make_map_spires.py).
Плитка пола sp_tiles и стены террас sp_wall — для брашей и рельефа.
У каждой постройки две детализации (make_props.add_lod_prop): ближняя и дальняя.
"""
import math
import numpy as np
from PIL import Image

import make_props as props

GOLD, GOLD_DARK, IVORY, GLOW, CRYSTAL = 'sp_gold', 'sp_gold_dark', 'sp_ivory', 'sp_glow', 'sp_crystal'
props.TILE.update({GOLD: 128, GOLD_DARK: 96, IVORY: 128, GLOW: 32, CRYSTAL: 64})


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


def loft(mesh, material, rings, closed=True, cap_start=False, cap_end=False):
    """поверхность по кольцам (R, N, 3). Кольца обходят сечение против часовой стрелки,
    если смотреть по направлению протяжки назад (наружная нормаль = вдоль кольца × вдоль протяжки)."""
    rings = np.asarray(rings, dtype=float)
    count_rings, count_points = rings.shape[:2]
    normals = grid_normals(rings, closed)
    faces = []
    columns = count_points if closed else count_points - 1
    for ring in range(count_rings - 1):
        for point in range(columns):
            following = (point + 1) % count_points
            a = ring * count_points + point
            b = ring * count_points + following
            c = (ring + 1) * count_points + following
            d = (ring + 1) * count_points + point
            faces.append((a, b, c))
            faces.append((a, c, d))
    mesh.add(material, rings.reshape(-1, 3), normals.reshape(-1, 3), faces)
    for use, ring_index, sign in ((cap_start, 0, -1), (cap_end, count_rings - 1, 1)):
        if not use:
            continue
        ring = rings[ring_index]
        center = ring.mean(axis=0)
        direction = rings[min(ring_index + 1, count_rings - 1)] - rings[max(ring_index - 1, 0)]
        normal = direction.mean(axis=0)
        normal = normal / (np.linalg.norm(normal) or 1) * sign
        positions = np.vstack([center[None], ring])
        cap_faces = []
        for point in range(count_points):
            following = (point + 1) % count_points
            if sign > 0:
                cap_faces.append((0, 1 + point, 1 + following))
            else:
                cap_faces.append((0, 1 + following, 1 + point))
        mesh.add(material, positions, np.repeat(normal[None], len(positions), axis=0), cap_faces)


def frames_along(path, side_hint):
    """рамки вдоль кривой: касательная T, поперечная W (горизонтальная, по подсказке), N = T × W."""
    path = np.asarray(path, dtype=float)
    tangents = np.gradient(path, axis=0)
    tangents /= np.linalg.norm(tangents, axis=1, keepdims=True)
    side = np.asarray(side_hint, dtype=float)
    sides = side - tangents * (tangents @ side)[:, None]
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


def lens_section(count, width, depth, flutes=0.0, flute_count=6, turn=0.0):
    """сечение-линза (ширина width по W, толщина depth по N) с желобками."""
    angles = np.linspace(0, 2 * math.pi, count, endpoint=False)
    radius = 1 + flutes * np.cos(flute_count * angles)
    local_x, local_y = np.cos(angles) * width / 2 * radius, np.sin(angles) * depth / 2 * radius
    cos_turn, sin_turn = math.cos(turn), math.sin(turn)
    return np.stack([local_x * cos_turn - local_y * sin_turn, local_x * sin_turn + local_y * cos_turn], axis=1)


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


def smooth(value):
    value = np.clip(value, 0, 1)
    return value * value * (3 - 2 * value)


# ================================================================ шпиль

def spire(x, y, base_z, height, radius, variant, detail=True):
    """шпиль; возвращает (сетка, точки для столкновений нижней части)."""
    mesh = props.Mesh()
    rings_count = max(8, int(height / (16 if detail else 48)))
    points_count = 24 if detail else 10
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
    # тёмное золото у основания: кольцо-цоколь
    base_rings = []
    for level, scale in ((0, 1.18), (10, 1.18), (14, 1.08)):
        section = lens_section(points_count, 2 * radius * scale * flare[0] / 1.35 * 1.35, 2 * radius * scale * width_ratio * flare[0],
                               0, 6, turn)
        base_rings.append(np.column_stack([x + section[:, 0], y + section[:, 1], np.full(points_count, base_z - 4 + level)]))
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
                                   for t in np.linspace(0, 1, 14 if detail else 5)])
            levels = np.linspace(0, 1, len(blade_path))
            sections = [lens_section(8 if detail else 4, 7 - 3 * level, 30 - 22 * level, 0, 4) for level in levels]
            sweep(mesh, GOLD_DARK, blade_path, sections, across, True, True)
            props.caster(blade_path)
    # парящий кристалл у вздутых шпилей и клинков
    if variant in (0, 2):
        top_z = base_z + height * 0.82
        center = rings[int(rings_count * 0.82)].mean(axis=0)
        bipyramid(mesh, CRYSTAL, (center[0], center[1], top_z + height * 0.16 + 24), radius * 0.42, radius * 0.9, radius * 0.6,
                  6 if detail else 4, turn)
    props.caster(rings[: rings_count // 2].reshape(-1, 3))
    props.caster(rings[rings_count // 2:].reshape(-1, 3))
    collision = rings[heights * height < 170].reshape(-1, 3)
    return mesh, collision


# ================================================================ арка

def arch_path(start, end, base_z, height, count):
    """стрельчатая кривая: вертикальные ноги, острая вершина."""
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    parameter = np.linspace(0, 1, count)
    # сгущение точек у ног и вершины
    parameter = 0.5 - 0.5 * np.cos(np.pi * parameter)
    lift = height * (1 - np.abs(2 * parameter - 1)) ** 0.55
    horizontal = start[None] + (end - start)[None] * parameter[:, None]
    return np.column_stack([horizontal, base_z + lift])


def arch(start, end, base_z, height, detail=True):
    """арка между ногами start и end; возвращает (сетка, списки точек столкновений)."""
    mesh = props.Mesh()
    count = 48 if detail else 16
    points_count = 14 if detail else 6
    path = arch_path(start, end, base_z, height, count)
    direction = np.array([end[0] - start[0], end[1] - start[1], 0.0])
    across = np.array([-direction[1], direction[0], 0.0]) / np.linalg.norm(direction)
    parameter = np.linspace(0, 1, count)
    middle = 1 - np.abs(2 * parameter - 1)                      # 0 у ног, 1 у вершины
    sections = [lens_section(points_count, 36 - 16 * level, 30 - 14 * level, 0.05 if detail else 0, 4) for level in middle]
    rings = sweep(mesh, GOLD, path, sections, across)
    # наружное ребро: тонкая полоса со стороны от центра арки
    _, sides, normals = frames_along(path, across)
    center = np.array([(start[0] + end[0]) / 2, (start[1] + end[1]) / 2, base_z])
    outward = path - center
    sign = np.sign(np.einsum('ij,ij->i', outward, normals))
    sign[sign == 0] = 1
    if detail:
        rib_path = path + normals * (sign * (17 - 7 * middle))[:, None]
        rib_sections = [lens_section(6, 12 - 4 * level, 9, 0, 4) for level in middle]
        sweep(mesh, GOLD_DARK, rib_path, rib_sections, across)
        # светящаяся полоса по внутренней стороне (средние 70 % кривой)
        inner = []
        for index in range(int(count * 0.15), int(count * 0.85)):
            surface = path[index] - normals[index] * sign[index] * (15 - 7 * middle[index]) * 1.02
            inner.append([surface - across * 3, surface + across * 3])
        loft(mesh, GLOW, np.array(inner), closed=False)
    # цоколи ног
    for foot in (start, end):
        plinth = []
        for level, scale in ((0, 1.0), (16, 1.0), (24, 0.8)):
            section = lens_section(points_count, 58 * scale, 52 * scale, 0, 4, math.atan2(direction[1], direction[0]))
            plinth.append(np.column_stack([foot[0] + section[:, 0], foot[1] + section[:, 1], np.full(points_count, base_z - 4 + level)]))
        loft(mesh, GOLD_DARK, np.array(plinth), True, False, True)
        props.caster(np.array(plinth).reshape(-1, 3))
    # кристалл над вершиной
    apex = path[count // 2]
    bipyramid(mesh, CRYSTAL, (apex[0], apex[1], apex[2] + 34), 11, 26, 16, 6 if detail else 4,
              math.atan2(direction[1], direction[0]))
    # тени и столкновения: куски кривой по 6 колец
    collisions = []
    for first in range(0, count - 1, 6):
        piece = rings[first:first + 7].reshape(-1, 3)
        props.caster(piece)
        collisions.append(piece)
    return mesh, collisions


# ================================================================ купол

def dome(x, y, base_z, radius, height, detail=True):
    mesh = props.Mesh()
    points_count = 48 if detail else 16
    drum_top = base_z + height * 0.42
    angles = np.linspace(0, 2 * math.pi, points_count, endpoint=False)
    circle = np.stack([np.cos(angles), np.sin(angles)], axis=1)
    def ring(level_radius, z):
        return np.column_stack([x + circle[:, 0] * level_radius, y + circle[:, 1] * level_radius, np.full(points_count, z)])
    # барабан: слегка сужается, внизу цоколь
    drum_levels = np.linspace(base_z, drum_top, 8 if detail else 3)
    drum = [ring(radius * (1.0 - 0.04 * (z - base_z) / (drum_top - base_z)), z) for z in drum_levels]
    loft(mesh, IVORY, np.array(drum), True)
    loft(mesh, GOLD_DARK, np.array([ring(radius + 8, base_z - 4), ring(radius + 8, base_z + 14), ring(radius + 1, base_z + 20)]), True)
    # светящийся пояс окон
    band_z = base_z + (drum_top - base_z) * 0.62
    loft(mesh, GLOW, np.array([ring(radius * 0.976 + 1.2, band_z - 7), ring(radius * 0.976 + 1.2, band_z + 7)]), True)
    # карниз
    top_radius = radius * 0.96
    loft(mesh, GOLD, np.array([ring(top_radius, drum_top - 2), ring(top_radius + 12, drum_top + 6), ring(top_radius + 12, drum_top + 14),
                               ring(top_radius, drum_top + 18)]), True)
    # чаша
    dome_height = height - (drum_top - base_z) - 40
    phis = np.linspace(0, math.pi / 2, 14 if detail else 5)
    cap = [ring(top_radius * math.cos(phi) + 0.5, drum_top + 18 + dome_height * math.sin(phi)) for phi in phis]
    cap[-1][:, :2] = (x, y)
    cap = np.array(cap)
    loft(mesh, GOLD, cap, True)
    # рёбра барабана и чаши
    rib_count = 12
    for index in range(rib_count):
        angle = 2 * math.pi * (index + 0.5) / rib_count
        out = np.array([math.cos(angle), math.sin(angle), 0.0])
        drum_path = np.array([[x + out[0] * (radius + 5), y + out[1] * (radius + 5), z] for z in np.linspace(base_z + 14, drum_top, 6 if detail else 2)])
        sweep(mesh, GOLD, drum_path, [np.array([[-7, -6], [7, -6], [5, 6], [-5, 6]], dtype=float)] * len(drum_path),
              np.array([-out[1], out[0], 0.0]))
        if detail and index % 2 == 0:
            meridian = np.array([[x + out[0] * (top_radius * math.cos(phi) + 4), y + out[1] * (top_radius * math.cos(phi) + 4),
                                  drum_top + 18 + dome_height * math.sin(phi) + 3 * math.sin(phi)] for phi in np.linspace(0.02, math.pi / 2 - 0.12, 10)])
            sweep(mesh, GOLD_DARK, meridian, [np.array([[-5, -3], [5, -3], [3, 4], [-3, 4]], dtype=float)] * len(meridian),
                  np.array([-out[1], out[0], 0.0]))
    # шпиль с кристаллом
    finial = np.array([ring(12, drum_top + 18 + dome_height - 6), ring(9, drum_top + 18 + dome_height + 18), ring(2, drum_top + 18 + dome_height + 44)])
    finial[:, :, :2] = np.array([x, y]) + (finial[:, :, :2] - np.array([x, y]))
    loft(mesh, GOLD_DARK, finial, True, False, True)
    bipyramid(mesh, CRYSTAL, (x, y, drum_top + 18 + dome_height + 64), 10, 22, 14, 6 if detail else 4)
    props.caster(np.array(drum).reshape(-1, 3))
    props.caster(cap.reshape(-1, 3))
    return mesh, drum_top + 18, cap.reshape(-1, 3)


# ================================================================ пилон

def pylon(x, y, base_z, turn_degrees, detail=True):
    mesh = props.Mesh()
    points_count = 36 if detail else 12
    turn = math.radians(turn_degrees)
    angles = np.linspace(0, 2 * math.pi, points_count, endpoint=False)
    petals = 0.72 + 0.28 * np.cos(3 * (angles - turn))
    rings = []
    levels = [(0, 46), (10, 48), (36, 42), (66, 32), (84, 34), (92, 26)]
    for z, radius in levels:
        rings.append(np.column_stack([x + np.cos(angles) * radius * petals, y + np.sin(angles) * radius * petals,
                                      np.full(points_count, base_z - 4 + z)]))
    rings = np.array(rings)
    loft(mesh, GOLD, rings[1:], True, False, True)
    loft(mesh, GOLD_DARK, rings[:2], True)
    # три светящиеся полосы по лепесткам
    if detail:
        for index in range(3):
            angle = turn + 2 * math.pi * index / 3
            out = np.array([math.cos(angle), math.sin(angle), 0.0])
            across = np.array([-out[1], out[0], 0.0])
            strip = []
            for z, radius in ((14, 48), (36, 42), (60, 34)):
                surface = np.array([x, y, base_z - 4 + z]) + out * radius * 1.005
                strip.append([surface - across * 3, surface + across * 3])
            loft(mesh, GLOW, np.array(strip), closed=False)
    bipyramid(mesh, CRYSTAL, (x, y, base_z + 150), 24, 50, 36, 6 if detail else 4, turn)
    props.caster(rings.reshape(-1, 3))
    return mesh, rings.reshape(-1, 3)


# ================================================================ парапет

def wall(cx, cy, radius, start, end, base_z, height, detail=True):
    """парапет по дуге; возвращает (сетка, четырёхугольники столкновений по участкам)."""
    mesh = props.Mesh()
    span = (end - start) % 360 or 360
    count = max(3, int(span * radius * math.pi / 180 / (20 if detail else 60)) + 1)
    azimuths = np.radians(start + span * np.linspace(0, 1, count))
    path_points = np.column_stack([cx + radius * np.cos(azimuths), cy + radius * np.sin(azimuths)])
    up = np.array([0.0, 0.0, 1.0])
    # тело: сечение в осях (W = вверх, N = наружу) — путь идёт по низу стены
    body_height = height - 10
    body = np.array([[0, -13], [body_height, -11], [body_height, 11], [0, 13]], dtype=float)
    path = np.column_stack([path_points, np.full(count, base_z - 4)])
    sweep(mesh, IVORY, path, [body] * count, up, True, True)
    coping = np.array([[body_height - 2, -15], [body_height + 6, -16], [height, -9], [height, 9], [body_height + 6, 16],
                       [body_height - 2, 15]], dtype=float)
    sweep(mesh, GOLD, path, [coping] * count, up, True, True)
    if detail:
        band = np.array([[body_height * 0.45, -11.6], [body_height * 0.45 + 6, -11.4], [body_height * 0.45 + 6, 11.4],
                         [body_height * 0.45, 11.6]], dtype=float)
        sweep(mesh, GLOW, path, [band] * count, up, False, False)
    quads = []
    for index in range(count - 1):
        first, second = path_points[index], path_points[index + 1]
        tangent = (second - first) / np.linalg.norm(second - first)
        normal = np.array([-tangent[1], tangent[0]])
        quad = [first - normal * 11, second - normal * 11, second + normal * 11, first + normal * 11]
        quads.append(quad)
        props.caster([(px, py, base_z - 4) for px, py in quad] + [(px, py, base_z + height) for px, py in quad])
    return mesh, quads


# ================================================================ кристалл над центром

def great_crystal(x, y, center_z, detail=True):
    mesh = props.Mesh()
    bipyramid(mesh, CRYSTAL, (x, y, center_z), 58, 150, 120, 8 if detail else 6, 0.2)
    bipyramid(mesh, CRYSTAL, (x + 70, y - 30, center_z - 60), 16, 40, 30, 6, 0.9)
    bipyramid(mesh, CRYSTAL, (x - 64, y + 44, center_z - 40), 14, 34, 26, 6, 0.4)
    # кольцо: тор, слегка наклонён
    ring_radius, tube = 170, 10
    count = 64 if detail else 24
    tube_count = 10 if detail else 5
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
    # три лопасти от кольца к кристаллу
    for index in range(3):
        angle = 2 * math.pi * index / 3 + 0.5
        outer = np.array([x + ring_radius * math.cos(angle), y + ring_radius * math.sin(angle) * math.cos(tilt),
                          center_z + ring_radius * math.sin(angle) * math.sin(tilt)])
        inner = np.array([x + 70 * math.cos(angle), y + 70 * math.sin(angle), center_z - 40])
        middle = (outer + inner) / 2 + np.array([0, 0, -50])
        blade_path = np.array([inner * (1 - t) ** 2 + 2 * middle * t * (1 - t) + outer * t * t for t in np.linspace(0, 1, 12 if detail else 5)])
        levels = np.linspace(0, 1, len(blade_path))
        sections = [lens_section(8, 30 - 18 * level, 7, 0, 4) for level in levels]
        sweep(mesh, GOLD_DARK, blade_path, sections, np.array([0.0, 0.0, 1.0]), True, True)
    props.caster(rings.reshape(-1, 3))
    return mesh


# ================================================================ текстуры

def _noise(size, beta, seed):
    local = np.random.default_rng(seed)
    white = local.normal(0, 1, (size, size))
    freq = np.fft.fftfreq(size)
    radius = np.hypot(freq[None, :], freq[:, None])
    radius[0, 0] = 1
    field = np.real(np.fft.ifft2(np.fft.fft2(white) / radius ** beta))
    field -= field.min()
    return field / (field.max() or 1)


def _engrave(base, distance, width, depth, light=(-0.6, -0.8)):
    """резной желобок по полю расстояний: тёмное дно и светлая и тёмная кромки по наклону."""
    inside = np.clip(1 - np.abs(distance) / width, 0, 1)
    gradient_y, gradient_x = np.gradient(distance)
    shade = (gradient_x * light[0] + gradient_y * light[1]) * np.sign(distance)
    edge = np.clip(1 - np.abs(np.abs(distance) - width) / 1.6, 0, 1)
    result = base * (1 - depth * inside[..., None])
    result = result + (edge * np.clip(shade, -1, 1))[..., None] * 38
    return result


def _stadium_distance(px, py, cx, cy, half_length, radius, vertical):
    if vertical:
        px, py, cx, cy = py, px, cy, cx
    dx = np.abs(px - cx) - half_length
    dx = np.maximum(dx, 0)
    return np.hypot(dx, py - cy) - radius


def tex_tiles(size=512):
    """плитка пола: повтор 256 единиц — четыре плиты 128, в каждой каплевидный желобок
    (по очереди вдоль и поперёк), на стыках ромбы тёмного золота."""
    coords = np.arange(size) + 0.5
    px, py = np.meshgrid(coords, coords)
    noise = _noise(size, 1.6, 501)[..., None]
    grain = _noise(size, 0.6, 502)[..., None]
    base = np.array([214, 186, 128])[None, None] * (0.86 + 0.18 * noise) + (grain - 0.5) * 14
    plate = size / 2
    local_x, local_y = px % plate, py % plate
    joints = np.minimum(np.minimum(local_x, plate - local_x), np.minimum(local_y, plate - local_y))
    base = base * (1 - 0.42 * np.clip(1 - joints / 2.2, 0, 1))[..., None]
    base = base + (np.clip(1 - np.abs(joints - 3.5) / 1.5, 0, 1) * 18)[..., None]
    distance = np.full(px.shape, 1e9)
    for row in range(2):
        for col in range(2):
            vertical = (row + col) % 2 == 1
            cx, cy = col * plate + plate / 2, row * plate + plate / 2
            distance = np.minimum(distance, np.abs(_stadium_distance(px, py, cx, cy, plate * 0.2, plate * 0.18, vertical)))
            distance = np.minimum(distance, np.abs(_stadium_distance(px, py, cx, cy, plate * 0.2, plate * 0.09, vertical)))
    base = _engrave(base, distance, 2.4, 0.38)
    # ромбы на стыках плит
    for cx in (0, plate, size):
        for cy in (0, plate, size):
            diamond = np.abs(px - cx) + np.abs(py - cy)
            inlay = diamond < plate * 0.11
            base[inlay] = base[inlay] * 0.55 + np.array([150, 104, 44]) * 0.45
            base = _engrave(base, diamond - plate * 0.11, 1.6, 0.25)
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def tex_gold(seed, color=(232, 206, 66), size=512):   # зелени больше: под фиолетовым светом остаётся золотом
    """золото: продольные шлифовочные полосы, крупные блики, изогнутые швы панелей."""
    coords = np.arange(size) + 0.5
    px, py = np.meshgrid(coords, coords)
    sheen = _noise(size, 2.2, seed)[..., None]
    streaks = _noise(size, 1.0, seed + 1)
    streaks = (np.roll(streaks, 0, axis=0) + np.roll(streaks, 3, axis=0) + np.roll(streaks, 7, axis=0)) / 3
    base = np.array(color)[None, None] * (0.72 + 0.5 * sheen) + ((streaks - 0.5) * 30)[..., None]
    base = base + np.clip(sheen - 0.7, 0, 1) * 160 * np.array([1.0, 0.92, 0.62])
    # швы: синусоиды
    distance = np.full(px.shape, 1e9)
    for index, (frequency, phase, step) in enumerate(((1, 0.3, 128), (2, 1.7, 256), (1, 2.9, 512))):
        wave = py - (step / 2 + 40 * np.sin(px / size * 2 * np.pi * frequency + phase))
        distance = np.minimum(distance, np.abs((wave + step / 2) % step - step / 2))
    base = _engrave(base, distance, 1.8, 0.45)
    pits = _noise(size, 0.2, seed + 2) > 0.985
    base[pits] *= 0.8
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def tex_ivory(seed, size=512):
    """светлый камень: тёплый, с тонкими прожилками и редкими швами плит."""
    coords = np.arange(size) + 0.5
    px, py = np.meshgrid(coords, coords)
    noise = _noise(size, 1.8, seed)
    warp = _noise(size, 2.0, seed + 1) * 40
    veins = np.abs(np.sin((px + py * 0.6 + warp * 6) / 38))
    base = np.array([232, 214, 188])[None, None] * (0.9 + 0.12 * noise[..., None])
    base = base * (1 - 0.08 * np.clip(1 - veins / 0.08, 0, 1))[..., None]
    joints_y = np.abs((py + size / 8) % (size / 4) - size / 8)
    joints_x = np.abs((px + (py // (size / 4)) % 2 * size / 4 + size / 4) % (size / 2) - size / 4)
    joint = np.minimum(joints_y, joints_x)
    base = _engrave(base, joint, 1.5, 0.3)
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def tex_wall(size=512):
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
            image[max(0, row - 1):row + 1] *= 0.6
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
    from scipy.spatial import cKDTree
    local = np.random.default_rng(551)
    seeds = local.random((40, 2)) * size
    tiled = np.concatenate([seeds + np.array([dx, dy]) * size for dx in (-1, 0, 1) for dy in (-1, 0, 1)])
    coords = np.arange(size) + 0.5
    px, py = np.meshgrid(coords, coords)
    distances, indices = cKDTree(tiled).query(np.column_stack([px.ravel(), py.ravel()]), k=2)
    cell = (indices[:, 0] % len(seeds)).reshape(size, size)
    edge = (distances[:, 1] - distances[:, 0]).reshape(size, size)
    brightness = local.random(len(seeds))[cell]
    gradient = (px / size * 0.4 + py / size * 0.2)
    mix = np.clip(0.25 + 0.6 * brightness + gradient * 0.3, 0, 1)[..., None]
    low, high = np.array([30, 120, 220]), np.array([190, 240, 255])
    base = low * (1 - mix) + high * mix
    base = base + (np.clip(1 - edge / 2.5, 0, 1) * 110)[..., None]
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
