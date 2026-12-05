"""Модели карты «Harbor» (05.12.2026, вторая версия): дома, деревья, кусты, ограды, ящики, бочки, камни -
сетки треугольников (make_props) со своими UV, скруглёнными краями и объёмом, как на «Островах».

Подключается из make_map_harbor.py. Каждая функция строит модель в мировых координатах и
возвращает make_props.Mesh (или добавляет в переданный); коллизию и тени ставит генератор карты.

Общие детали:
  bevel_box       блок с фасками по всем рёбрам (выпуклая оболочка 24 точек), рисунок на каждой
                  грани по своим осям блока (при любом повороте) или целиком на грань (ящики)
  log             бревно: цилиндр с UV вдоль волокон, торцы с годовыми кольцами
  extrude         выпуклый профиль, вытянутый вдоль оси (скаты крыш, стога), UV по длине и по профилю
  lathe_uv        тело вращения с UV (бочки, башня, колодец)
  card            плоская карточка листвы с альфой (ветка ели, пучок хвои, гроздь листьев)

Дома: log (сруб из брёвен с выступающими концами на углах), plank (доски с нащельниками, угловые
столбы), timber (фахверк: штукатурка и выступающие брусья с раскосами), stone (кладка с угловыми
камнями). Окна с рамой, тёмным стеклом, ставнями и подоконником; дверь в раме с козырьком;
двускатная крыша - скаты с толщиной и скруглённым краем у соломы, конёк, фронтоны; трубы.

Деревья и кусты - из карточек листвы (альфа-тест), нормали от середины кроны наружу (крона
освещается целиком, без клеток); внутри тёмная сплошная сердцевина, чтобы крона не просвечивала.
"""
import math
import numpy as np
from scipy.spatial import ConvexHull

import make_props as props


def frame(angle_degrees):
    a = math.radians(angle_degrees)
    return np.array([math.cos(a), math.sin(a), 0.0]), np.array([-math.sin(a), math.cos(a), 0.0]), np.array([0, 0, 1.0])


# ================================================================ блок с фасками

def bevel_box(mesh, material, center, axes, half, bevel=2.0, tile=128.0, fit=False, uv_offset=(0.0, 0.0)):
    """блок: середина center, оси axes (три единичных вектора), полуразмеры half; рёбра срезаны
    фаской bevel. fit - рисунок целиком на каждую грань (ящики), иначе повтор через tile единиц."""
    ax, ay, az = [np.asarray(axis, float) for axis in axes]
    hx, hy, hz = [max(0.6, value) for value in half]
    b = min(bevel, hx * 0.45, hy * 0.45, hz * 0.45)
    local = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                local += [(sx * hx, sy * (hy - b), sz * (hz - b)), (sx * (hx - b), sy * hy, sz * (hz - b)),
                          (sx * (hx - b), sy * (hy - b), sz * hz)]
    local = np.array(local)
    hull = ConvexHull(local)
    center = np.asarray(center, float)
    rotation = np.stack([ax, ay, az], axis=1)          # локальное -> мир
    positions, normals, faces, uvs = [], [], [], []
    for simplex, equation in zip(hull.simplices, hull.equations):
        corners = local[simplex]
        normal_local = equation[:3]
        if np.dot(np.cross(corners[1] - corners[0], corners[2] - corners[0]), normal_local) < 0:
            corners = corners[[0, 2, 1]]
        axis = int(np.argmax(np.abs(normal_local)))
        for corner in corners:
            x, y, z = corner
            if axis == 0:
                u, v, su, sv = y + hy, hz - z, 2 * hy, 2 * hz
            elif axis == 1:
                u, v, su, sv = x + hx, hz - z, 2 * hx, 2 * hz
            else:
                u, v, su, sv = x + hx, hy - y, 2 * hx, 2 * hy
            if fit:
                uvs.append((u / su, v / sv))
            else:
                uvs.append(((u + uv_offset[0]) / tile, (v + uv_offset[1]) / tile))
            positions.append(center + rotation @ corner)
            normals.append(rotation @ normal_local)
        base = len(positions) - 3
        faces.append((base, base + 1, base + 2))
    mesh.add(material, positions, normals, faces, uvs)
    return np.array(positions)


def box_at(mesh, material, center, angle, size, bevel=2.0, tile=128.0, fit=False, tilt=None):
    """блок по углу поворота вокруг вертикали: size - (вдоль, поперёк, высота), center - середина."""
    ax, ay, az = frame(angle)
    if tilt is not None:              # небольшой наклон (камни кладки): поворот осей
        roll, pitch = tilt
        cr, sr, cp, sp = math.cos(roll), math.sin(roll), math.cos(pitch), math.sin(pitch)
        ay, az = ay * cr + az * sr, -ay * sr + az * cr
        ax, az = ax * cp + az * sp, -ax * sp + az * cp
    return bevel_box(mesh, material, center, (ax, ay, az), (size[0] / 2, size[1] / 2, size[2] / 2), bevel, tile, fit)


# ================================================================ бревно, профиль, тело вращения

def log(mesh, start, end, radius, material='hb_logwood', cap='hb_log_end', sides=10, tile=128.0, radius_end=None,
        seed=0, caps=True):
    """бревно: волокна вдоль (u по длине), торцы - кольца."""
    start = np.asarray(start, float)
    end = np.asarray(end, float)
    radius_end = radius if radius_end is None else radius_end
    axis = end - start
    length = np.linalg.norm(axis)
    axis /= length
    helper = np.array([0, 0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0, 0])
    side_u = np.cross(axis, helper)
    side_u /= np.linalg.norm(side_u)
    side_v = np.cross(axis, side_u)
    random = np.random.default_rng(abs(int(seed)))
    wobble = 1 + random.uniform(-0.05, 0.05, sides)
    segments = max(1, int(math.ceil(length / 48)))
    positions, normals, faces, uvs = [], [], [], []
    turn = random.uniform(0, 2 * math.pi)
    for row in range(segments + 1):
        share = row / segments
        point = start + (end - start) * share
        current = radius + (radius_end - radius) * share
        for column in range(sides + 1):
            angle = turn + 2 * math.pi * column / sides
            offset = math.cos(angle) * side_u + math.sin(angle) * side_v
            positions.append(point + offset * current * wobble[column % sides])
            normals.append(offset)
            uvs.append((share * length / tile, column / sides * 2 * math.pi * radius / tile))
    for row in range(segments):
        for column in range(sides):
            a = row * (sides + 1) + column
            b, c, d = a + 1, a + sides + 2, a + sides + 1
            faces += [(a, b, c), (a, c, d)]
    mesh.add(material, positions, normals, faces, uvs)
    if caps:
        for center, current, sign in ((end, radius_end, 1), (start, radius, -1)):
            ring, ring_uv = [center], [(0.5, 0.5)]
            for column in range(sides):
                angle = turn + 2 * math.pi * column / sides
                offset = math.cos(angle) * side_u + math.sin(angle) * side_v
                ring.append(center + offset * current * wobble[column])
                ring_uv.append((0.5 + 0.46 * math.cos(angle), 0.5 + 0.46 * math.sin(angle)))
            cap_faces = [(0, k, k % sides + 1) if sign > 0 else (0, k % sides + 1, k) for k in range(1, sides + 1)]
            mesh.add(cap, ring, [axis * sign] * len(ring), cap_faces, ring_uv)


def extrude(mesh, material, origin, along, across, profile, half_length, tile=128.0, cap=None, smooth_angle=40.0):
    """выпуклый профиль [(a, z)] (a - вдоль across, z - мировая высота) вытянут вдоль along на
    ±half_length. UV: u - вдоль, v - по обводу профиля. Рёбра с поворотом меньше smooth_angle
    сглажены (скруглённый край читается округлым)."""
    origin = np.asarray(origin, float)
    along = np.asarray(along, float)
    across = np.asarray(across, float)
    count = len(profile)
    # обход против часовой стрелки в плоскости (across, z) при взгляде с +along
    area = sum(profile[i][0] * profile[(i + 1) % count][1] - profile[(i + 1) % count][0] * profile[i][1]
               for i in range(count))
    if area < 0:
        profile = profile[::-1]

    def world(a, z, w):
        point = origin + across * a + along * w
        return np.array([point[0], point[1], z])
    edge_normals = []
    for index in range(count):
        (a0, z0), (a1, z1) = profile[index], profile[(index + 1) % count]
        n2 = np.array([z1 - z0, -(a1 - a0)], float)    # наружу для обхода против часовой
        n2 /= np.linalg.norm(n2) + 1e-12
        edge_normals.append(across * n2[0] + np.array([0, 0, n2[1]]))
    perimeter = 0.0
    positions, normals, faces, uvs = [], [], [], []
    for index in range(count):
        (a0, z0), (a1, z1) = profile[index], profile[(index + 1) % count]
        edge = math.hypot(a1 - a0, z1 - z0)
        normal = edge_normals[index]
        corner_normals = []
        for neighbour in (edge_normals[index - 1], edge_normals[(index + 1) % count]):
            if np.degrees(math.acos(np.clip(np.dot(neighbour, normal), -1, 1))) < smooth_angle:
                mixed = neighbour + normal
                corner_normals.append(mixed / np.linalg.norm(mixed))
            else:
                corner_normals.append(normal)
        base = len(positions)
        for (a, z), n, s in (((a0, z0), corner_normals[0], perimeter), ((a1, z1), corner_normals[1], perimeter + edge)):
            for w in (-half_length, half_length):
                positions.append(world(a, z, w))
                normals.append(n)
                uvs.append(((w + half_length) / tile, s / tile))
        # 0: (p0, -L), 1: (p0, +L), 2: (p1, -L), 3: (p1, +L); наружу - против часовой
        faces += [(base, base + 2, base + 3), (base, base + 3, base + 1)]
        perimeter += edge
    mesh.add(material, positions, normals, faces, uvs)
    if cap:
        for sign in (1, -1):
            ring = [world(a, z, sign * half_length) for a, z in profile]
            ring_uv = [(a / tile, -z / tile) for a, z in profile]
            cap_faces = [(0, k, k + 1) if sign < 0 else (0, k + 1, k) for k in range(1, count - 1)]
            mesh.add(cap, ring, [along * sign] * count, cap_faces, ring_uv)


def lathe_uv(mesh, material, center, profile, sides=16, tile=128.0, fit_v=False, cap_top=None, cap_bottom=None):
    """тело вращения: profile - (радиус, высота над center) сверху вниз; UV: u по окружности,
    v по образующей (fit_v - вся высота на один рисунок: обручи бочки)."""
    center = np.asarray(center, float)
    lengths = [0.0]
    for (r0, z0), (r1, z1) in zip(profile, profile[1:]):
        lengths.append(lengths[-1] + math.hypot(r1 - r0, z1 - z0))
    total = lengths[-1] or 1.0
    mean_radius = sum(r for r, _ in profile) / len(profile)
    positions, normals, faces, uvs = [], [], [], []
    for index, (radius, height) in enumerate(profile):
        before = profile[max(index - 1, 0)]
        after = profile[min(index + 1, len(profile) - 1)]
        tangent_r, tangent_z = after[0] - before[0], after[1] - before[1]
        outward_r, outward_z = -tangent_z, tangent_r
        size = math.hypot(outward_r, outward_z) or 1.0
        outward_r, outward_z = outward_r / size, outward_z / size
        for column in range(sides + 1):
            angle = 2 * math.pi * column / sides
            direction = np.array([math.cos(angle), math.sin(angle), 0.0])
            positions.append(center + direction * radius + np.array([0, 0, height]))
            normal = direction * outward_r + np.array([0, 0, outward_z])
            normals.append(normal / (np.linalg.norm(normal) + 1e-9))
            u = column / sides * (2 if fit_v else 2 * math.pi * mean_radius / tile)
            uvs.append((u, lengths[index] / total if fit_v else lengths[index] / tile))
    columns = sides + 1
    for row in range(len(profile) - 1):
        for column in range(sides):
            a = row * columns + column
            b, c, d = a + 1, a + columns + 1, a + columns
            faces += [(a, c, b), (a, d, c)]
    mesh.add(material, positions, normals, faces, uvs)
    for material_cap, (radius, height), sign in ((cap_top, profile[0], 1), (cap_bottom, profile[-1], -1)):
        if material_cap and radius > 0.01:
            ring, ring_uv = [center + np.array([0, 0, height])], [(0.5, 0.5)]
            for column in range(sides):
                angle = 2 * math.pi * column / sides
                ring.append(center + np.array([math.cos(angle) * radius, math.sin(angle) * radius, height]))
                ring_uv.append((0.5 + 0.46 * math.cos(angle), 0.5 + 0.46 * math.sin(angle)))
            cap_faces = [(0, k, k % sides + 1) if sign > 0 else (0, k % sides + 1, k) for k in range(1, sides + 1)]
            mesh.add(material_cap, ring, [(0, 0, sign)] * len(ring), cap_faces, ring_uv)


def card(mesh, material, base, axis_u, axis_v, length, width, normal_of, uv=(0, 0, 1, 1), offset_v=0.5):
    """карточка листвы: от base вдоль axis_u на length, поперёк axis_v на width (base - на
    линии v = offset_v). normal_of(point) - нормаль в вершине (от середины кроны наружу)."""
    base = np.asarray(base, float)
    axis_u = np.asarray(axis_u, float)
    axis_v = np.asarray(axis_v, float)
    u0, v0, u1, v1 = uv
    corners = [base - axis_v * width * offset_v, base + axis_u * length - axis_v * width * offset_v,
               base + axis_u * length + axis_v * width * (1 - offset_v), base + axis_v * width * (1 - offset_v)]
    uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    mesh.add(material, corners, [normal_of(point) for point in corners], [(0, 1, 2), (0, 2, 3)], uvs)


# ================================================================ деревья и кусты

def fir(x, y, ground, height, seed):
    """ель (как на образце): ствол с корой, ярусы веток-карточек вниз-наружу, к верху короче;
    внутри тёмный конус хвои; верхушка - пучок вертикальных карточек."""
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    trunk = height * 0.045
    log(mesh, (x, y, ground - 4), (x, y, ground + height * 0.93), trunk, 'hb_bark', 'hb_log_end', sides=8, tile=72,
        radius_end=trunk * 0.25, seed=seed, caps=False)
    axis_center = lambda z: np.array([x, y, z])

    def normal_of(point):
        offset = point - axis_center(point[2] - height * 0.08)
        offset[2] *= 0.6
        return offset / (np.linalg.norm(offset) + 1e-9)
    # тёмная сердцевина
    lathe_uv(mesh, 'hb_needles', (x, y, ground), [(0.0, height * 0.985), (height * 0.07, height * 0.8),
                                                  (height * 0.17, height * 0.45), (height * 0.19, height * 0.24),
                                                  (height * 0.05, height * 0.2)], sides=9, tile=60)
    whorls = 19
    for number in range(whorls):
        share = number / (whorls - 1)                     # 0 - низ, 1 - верх
        z = ground + height * (0.21 + 0.74 * share) + random.uniform(-3, 3)
        reach = height * (0.33 * (1 - share) ** 0.9 + 0.045) * random.uniform(0.88, 1.08)
        branches = 8 if share < 0.6 else (6 if share < 0.85 else 4)
        turn = random.uniform(0, 2 * math.pi)
        for k in range(branches):
            angle = turn + 2 * math.pi * k / branches + random.uniform(-0.25, 0.25)
            outward = np.array([math.cos(angle), math.sin(angle), 0.0])
            droop = -0.32 - 0.25 * (1 - share) + random.uniform(-0.08, 0.08)
            direction = outward + np.array([0, 0, droop])
            direction /= np.linalg.norm(direction)
            side = np.cross(np.array([0, 0, 1.0]), outward)
            roll = random.uniform(-0.35, 0.35)
            across = side * math.cos(roll) + np.array([0, 0, 1.0]) * math.sin(roll)
            start = np.array([x, y, z]) + outward * trunk * 0.6
            length = reach * random.uniform(0.9, 1.1)
            card(mesh, 'hb_fir', start, direction, across, length, length * 0.5, normal_of)
            if share < 0.75 and random.random() < 0.6:   # вторая ветка поперёк - объём
                across2 = side * math.cos(roll + 1.3) + np.array([0, 0, 1.0]) * math.sin(roll + 1.3)
                card(mesh, 'hb_fir', start + np.array([0, 0, -3]), direction, across2, length * 0.85, length * 0.42,
                     normal_of)
    for k in range(3):                                   # верхушка
        angle = math.pi * k / 3
        across = np.array([math.cos(angle), math.sin(angle), 0.0])
        card(mesh, 'hb_fir', (x, y, ground + height * 0.86), np.array([0, 0, 1.0]), across, height * 0.15,
             height * 0.07, normal_of)
    hull = [(x + height * 0.33 * math.cos(a), y + height * 0.33 * math.sin(a), ground + height * 0.18)
            for a in np.linspace(0, 2 * math.pi, 10, endpoint=False)] + [(x, y, ground + height)]
    return mesh, hull


def oak(x, y, ground, height, seed):
    """лиственное дерево: ствол с корой и ветви к кроне; крона - грозди листвы-карточки по
    поверхности неровного эллипсоида, внутри тёмные сферы листвы."""
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    trunk = height * 0.07
    top = np.array([x, y, ground + height * 0.46])
    log(mesh, (x, y, ground - 4), tuple(top), trunk, 'hb_bark', 'hb_log_end', sides=10, tile=72, radius_end=trunk * 0.7,
        seed=seed, caps=False)
    crown = np.array([x + random.uniform(-6, 6), y + random.uniform(-6, 6), ground + height * 0.68])
    radii = np.array([height * 0.36, height * 0.36, height * 0.27]) * random.uniform(0.92, 1.08)
    for k in range(5):
        angle = 2 * math.pi * k / 5 + random.uniform(-0.3, 0.3)
        tip = crown + np.array([math.cos(angle) * radii[0] * 0.6, math.sin(angle) * radii[1] * 0.6, random.uniform(-10, 25)])
        log(mesh, tuple(top - np.array([0, 0, 10])), tuple(tip), trunk * 0.42, 'hb_bark', 'hb_log_end', sides=6, tile=72,
            radius_end=trunk * 0.12, seed=seed + k, caps=False)
    # тёмная сердцевина
    for k in range(4):
        center = crown + random.uniform(-0.35, 0.35, 3) * radii
        size = radii * random.uniform(0.5, 0.62)
        points, faces = props.icosphere(1)
        points = points * size + center
        mesh.add('hb_leaves', points, props.vertex_normals(points, faces), faces)

    def normal_of(point):
        offset = (point - crown) / radii
        return offset / (np.linalg.norm(offset) + 1e-9)
    # грозди на поверхности
    lumps = [random.normal(0, 1, 3) for _ in range(7)]
    count = 150
    for _ in range(count):
        direction = random.normal(0, 1, 3)
        direction[2] = abs(direction[2]) * 0.8 + direction[2] * 0.4
        direction /= np.linalg.norm(direction)
        bump = 1 + 0.15 * max(np.dot(direction, lump / np.linalg.norm(lump)) for lump in lumps)
        depth = random.uniform(0.72, 1.02) * bump
        center = crown + direction * radii * depth
        size = height * random.uniform(0.2, 0.3)
        # карточка поперёк направления наружу, повёрнута случайно
        helper = np.array([0, 0, 1.0]) if abs(direction[2]) < 0.9 else np.array([1.0, 0, 0])
        tangent = np.cross(direction, helper)
        tangent /= np.linalg.norm(tangent)
        bitangent = np.cross(direction, tangent)
        spin = random.uniform(0, 2 * math.pi)
        axis_u = tangent * math.cos(spin) + bitangent * math.sin(spin)
        axis_v = np.cross(direction, axis_u)
        card(mesh, 'hb_oakleaves', center - axis_u * size / 2, axis_u, axis_v, size, size, normal_of)
    hull = [tuple(crown + radii * np.array([math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)]) * 1.05)
            for a in np.linspace(0, 2 * math.pi, 10, endpoint=False) for b in (-0.9, 0, 0.9)]
    hull += [(x - trunk, y - trunk, ground), (x + trunk, y + trunk, ground)]
    return mesh, hull


def bush(x, y, ground, kind, size, seed):
    """куст: карточки (пучки хвои или грозди листьев) веером из земли и по полусфере, внутри
    тёмная сердцевина."""
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    material = {'mugo': 'hb_pinetuft', 'shrub': 'hb_bushleaves', 'fern': 'hb_fernleaves'}[kind]
    height = size * (0.7 if kind == 'mugo' else (0.8 if kind == 'shrub' else 0.45))
    center = np.array([x, y, ground + height * 0.35])

    def normal_of(point):
        offset = point - center
        offset[2] = abs(offset[2]) + height * 0.3
        return offset / (np.linalg.norm(offset) + 1e-9)
    points, faces = props.icosphere(1)
    core = points * np.array([size * 0.3, size * 0.3, height * 0.32]) + center
    mesh.add('hb_needles' if kind == 'mugo' else 'hb_leaves', core, props.vertex_normals(core, faces), faces)
    count = 16 if kind != 'fern' else 12
    for k in range(count):
        angle = 2 * math.pi * k / count + random.uniform(-0.3, 0.3)
        outward = np.array([math.cos(angle), math.sin(angle), 0.0])
        lean = random.uniform(0.35, 1.1)
        up = np.array([0, 0, 1.0])
        axis_u = up * math.cos(lean * 0.9) + outward * math.sin(lean * 0.9)    # снизу вверх-наружу
        axis_v = np.cross(axis_u, outward)
        axis_v /= np.linalg.norm(axis_v) + 1e-9
        length = height * random.uniform(0.85, 1.25)
        base = np.array([x, y, ground - 2]) + outward * size * random.uniform(0.0, 0.2)
        # пучок хвои: основание внизу рисунка (v = 1), кисть - вверху
        card(mesh, material, base - axis_v * length * 0.5 + axis_u * 0, axis_v, axis_u, length, length, normal_of,
             uv=(0, 1, 1, 0), offset_v=0.0)
    return mesh


# ================================================================ дома

ROOF_MATERIAL = {'thatch': 'hb_thatch', 'shingle': 'hb_shingle', 'tile': 'hb_tile'}


def window(mesh, point, normal_dir, along, z, width=24, height=28, wall_material='hb_plank_dark'):
    """окно на стене: рама, тёмное стекло, ставни, подоконник. point - на поверхности стены,
    normal_dir - наружу."""
    angle = math.degrees(math.atan2(along[1], along[0]))
    out = np.asarray(normal_dir, float)[:2]
    along = np.asarray(along, float)[:2]
    center = np.asarray(point, float)[:2]
    box_at(mesh, 'hb_cave', tuple(center + out * 0.5) + (z + height / 2,), angle, (width, 2, height), 0.5)
    frame_out = out * 2.2
    for offset_u, size in ((-(width / 2 + 2), (4, 4.4, height + 8)), (width / 2 + 2, (4, 4.4, height + 8))):
        box_at(mesh, wall_material, tuple(center + along * offset_u + frame_out) + (z + height / 2,), angle, size, 1.0, 64)
    for offset_z, size in ((-2, (width + 8, 4.4, 4)), (height + 2, (width + 8, 4.4, 4))):
        box_at(mesh, wall_material, tuple(center + frame_out) + (z + offset_z,), angle, size, 1.0, 64)
    box_at(mesh, wall_material, tuple(center + out * 4) + (z - 5,), angle, (width + 12, 8, 3), 1.0, 64)     # подоконник
    for side in (-1, 1):                                                                                   # ставни
        box_at(mesh, 'hb_plank', tuple(center + along * side * (width / 2 + 4 + width / 4) + out * 2.5) + (z + height / 2,),
               angle, (width / 2, 2.5, height + 2), 0.8, 96)


def door(mesh, point, out, along, z, width=30, height=54):
    angle = math.degrees(math.atan2(along[1], along[0]))
    center = np.asarray(point, float)[:2]
    out = np.asarray(out, float)[:2]
    along = np.asarray(along, float)[:2]
    box_at(mesh, 'hb_plank', tuple(center + out * 0.8) + (z + height / 2,), angle, (width, 2.5, height), 0.6, 120)
    for side in (-1, 1):
        box_at(mesh, 'hb_plank_dark', tuple(center + along * side * (width / 2 + 2.5) + out * 2) + (z + height / 2 + 2,),
               angle, (5, 5, height + 4), 1.2, 64)
    box_at(mesh, 'hb_plank_dark', tuple(center + out * 2) + (z + height + 3,), angle, (width + 12, 5, 6), 1.2, 64)
    box_at(mesh, 'hb_plank_dark', tuple(center + out * 7) + (z + height + 9,), angle, (width + 20, 14, 2.5), 0.8, 64)
    box_at(mesh, 'hb_fieldstone', tuple(center + out * 10) + (z - 2,), angle, (width + 10, 18, 5), 1.5, 96)


def roof(mesh, center, along, across, length, width, top, data):
    """двускатная крыша: скаты с толщиной (у соломы толстые со скруглённым краем), конёк,
    фронтоны. Возвращает (высота конька, точки для оболочки тени)."""
    thatch = data['roof'] == 'thatch'
    overhang = 20 if thatch else 15
    half = width / 2 + overhang
    ridge = max(data['ridge'], half * 1.05)
    slope = ridge / half
    thick = 15 if thatch else 6
    under = lambda a: thick * (1.25 - 0.25 * a / half)
    peak = top - 2 + slope * width / 2 + under(width / 2)
    material = ROOF_MATERIAL[data['roof']]
    cx, cy = center
    origin = np.array([cx, cy, 0.0])
    norm = math.hypot(1, slope)
    for side in (1, -1):
        # точки профиля в осях (a поперёк от конька, z)
        tip_top = (half, peak - slope * half)
        tip_low = (half - thick * slope / norm, peak - slope * half - thick / norm)
        profile = [(0, peak), tip_top]
        if thatch:          # скруглённый край: полукруг от верха ската к низу, наружу по скату
            mid = np.array([(tip_top[0] + tip_low[0]) / 2, (tip_top[1] + tip_low[1]) / 2])
            down = np.array([1 / norm, -slope / norm])
            perp = np.array([slope / norm, 1 / norm])
            for angle in np.linspace(math.pi / 2, -math.pi / 2, 7)[1:-1]:
                point = mid + perp * thick / 2 * math.sin(angle) + down * thick * 0.6 * math.cos(angle)
                profile.append((point[0], point[1]))
        profile += [tip_low, (0, peak - thick * 1.3)]
        profile = [(a * side, z) for a, z in profile]
        extrude(mesh, material, origin, along, across, profile, length / 2 + overhang * 0.8, tile=170 if thatch else 150,
                cap=material)
    if thatch:
        log(mesh, tuple(origin + along * -(length / 2 + overhang * 0.8) + np.array([0, 0, peak - 3])),
            tuple(origin + along * (length / 2 + overhang * 0.8) + np.array([0, 0, peak - 3])), 11, 'hb_thatch', 'hb_thatch',
            sides=10, tile=170)
    else:
        log(mesh, tuple(origin + along * -(length / 2 + overhang * 0.8) + np.array([0, 0, peak])),
            tuple(origin + along * (length / 2 + overhang * 0.8) + np.array([0, 0, peak])), 5 if material == 'hb_shingle' else 7,
            'hb_plank_dark' if material == 'hb_shingle' else 'hb_tile', 'hb_plank_dark', sides=8, tile=120)
    gable = {'log': 'hb_plank', 'plank': 'hb_plank', 'timber': 'hb_plaster', 'stone': 'hb_stone'}[data['walls']]
    extrude(mesh, gable, origin, along, across, [(-width / 2, top - 1), (width / 2, top - 1), (0, peak - thick * 1.2)],
            length / 2 - 1, tile=150, cap=gable)
    hull_points = [tuple(origin + along * s * (length / 2 + overhang) + across * a + np.array([0, 0, z]))
                   for s in (-1, 1) for a, z in ((-half, peak - slope * half - thick), (half, peak - slope * half - thick),
                                                 (0, peak + 4))]
    return peak, hull_points


def house(data, ground):
    """дом целиком: Mesh и точки оболочек для теней [(точки, уровень)]."""
    cx, cy = data['center']
    length, width = data['size']
    angle = data['angle']
    height = data['height']
    walls = data['walls']
    along, across, up = frame(angle)
    Z0 = data['z0']
    top = Z0 + height
    mesh = props.Mesh()
    random = np.random.default_rng(int(abs(cx * 7 + cy * 13)) % 100000)
    hulls = []
    # цоколь из камня
    if Z0 + 10 - ground > 3:
        box_at(mesh, 'hb_fieldstone', (cx, cy, (ground + Z0 + 10) / 2), angle, (length + 12, width + 12, Z0 + 10 - ground), 3,
               150)
    body_z0 = Z0 + 10
    surface = width / 2
    if walls == 'log':
        r = 8.5
        step = 2 * r * 0.9
        courses = int((top - body_z0) // step) + 1
        box_at(mesh, 'hb_plank_dark', (cx, cy, (body_z0 + top) / 2), angle, (length - 2 * r, width - 2 * r, top - body_z0), 2, 128)
        for course in range(courses):
            for direction, offset_dir, span, side_span in ((along, across, length, width), (across, along, width, length)):
                z = body_z0 + r + course * step + (step / 2 if direction is across else 0)
                if z > top - r * 0.6:
                    continue
                for sign in (-1, 1):
                    middle = np.array([cx, cy, 0]) + np.append(offset_dir[:2] * sign * (side_span / 2 - r * 0.3), 0)
                    extra = random.uniform(14, 22)
                    start = middle - direction * (span / 2 + extra) + np.array([0, 0, z])
                    end = middle + direction * (span / 2 + extra) + np.array([0, 0, z])
                    log(mesh, start, end, r * random.uniform(0.92, 1.08), 'hb_logwood', 'hb_log_end', sides=9, tile=128,
                        seed=int(z * 7 + sign * 3 + (1 if direction is across else 0)))
        surface = width / 2 + r * 0.4
    else:
        material = {'plank': 'hb_plank', 'timber': 'hb_plaster', 'stone': 'hb_stone'}[walls]
        box_at(mesh, material, (cx, cy, (body_z0 + top) / 2), angle, (length, width, top - body_z0), 3,
               {'plank': 150, 'timber': 200, 'stone': 190}[walls])
        if walls == 'plank':
            for sx in (-1, 1):
                for sy in (-1, 1):
                    corner = np.array([cx, cy]) + along[:2] * sx * length / 2 + across[:2] * sy * width / 2
                    box_at(mesh, 'hb_logwood', (corner[0], corner[1], (body_z0 + top) / 2), angle, (14, 14, top - body_z0 + 4), 3,
                           128)
            for direction, span, side_span, dir_out in ((along, length, width, across), (across, width, length, along)):
                for sign in (-1, 1):
                    out = dir_out[:2] * sign * (side_span / 2 + 1.5)
                    count = int(span // 46)
                    for k in range(1, count):
                        point = np.array([cx, cy]) + direction[:2] * (k * span / count - span / 2) + out
                        box_at(mesh, 'hb_plank_dark', (point[0], point[1], (body_z0 + top) / 2),
                               math.degrees(math.atan2(direction[1], direction[0])), (4, 3, top - body_z0 - 4), 0.8, 96)
                    for z in (body_z0 + 3, top - 3):
                        point = np.array([cx, cy]) + out
                        box_at(mesh, 'hb_plank_dark', (point[0], point[1], z), math.degrees(math.atan2(direction[1], direction[0])),
                               (span + 4, 4, 7), 1.2, 128)
        elif walls == 'timber':
            beam = 9
            for direction, span, side_span, dir_out in ((along, length, width, across), (across, width, length, along)):
                beam_angle = math.degrees(math.atan2(direction[1], direction[0]))
                for sign in (-1, 1):
                    out = dir_out[:2] * sign * (side_span / 2 + 2)
                    for z in (body_z0 + beam / 2, (body_z0 + top) / 2, top - beam / 2):
                        point = np.array([cx, cy]) + out
                        box_at(mesh, 'hb_plank_dark', (point[0], point[1], z), beam_angle, (span + 6, 5, beam), 1.5, 96)
                    count = max(2, int(round(span / 70)))
                    for k in range(count + 1):
                        u = k * span / count - span / 2
                        point = np.array([cx, cy]) + direction[:2] * u + out
                        box_at(mesh, 'hb_plank_dark', (point[0], point[1], (body_z0 + top) / 2), beam_angle, (beam, 5, top - body_z0),
                               1.5, 96)
                        if k < count and k % 2 == 0:     # раскосы в нижних полях
                            z_low, z_high = body_z0 + beam, (body_z0 + top) / 2 - beam / 2
                            width_panel = span / count
                            middle = np.array([cx, cy]) + direction[:2] * (u + width_panel / 2) + out
                            diagonal = math.hypot(width_panel, z_high - z_low)
                            tilt = math.atan2(z_high - z_low, width_panel)
                            box_at(mesh, 'hb_plank_dark', (middle[0], middle[1], (z_low + z_high) / 2), beam_angle,
                                   (diagonal, 4.5, beam * 0.8), 1.2, 96, tilt=(0.0, -tilt))
        else:   # камень: угловые камни через ряд
            for sx in (-1, 1):
                for sy in (-1, 1):
                    corner = np.array([cx, cy]) + along[:2] * sx * length / 2 + across[:2] * sy * width / 2
                    z = body_z0
                    level = 0
                    while z < top - 8:
                        block_h = random.uniform(18, 24)
                        long_along = level % 2 == 0
                        size = (30 if long_along else 18, 18 if long_along else 30, block_h - 1)
                        shift = along[:2] * sx * (-size[0] / 2 + 8) + across[:2] * sy * (-size[1] / 2 + 8)
                        point = corner + shift
                        box_at(mesh, 'hb_fieldstone', (point[0], point[1], z + block_h / 2), angle,
                               (size[0], size[1], size[2]), 2.5, 120)
                        z += block_h
                        level += 1
    # окна и дверь
    window_z = Z0 + height * 0.42
    for side in (1, -1):
        out = across * side
        count = max(1, int(length // 95))
        for number in range(count):
            u = ((number + 0.5) / count - 0.5) * length * 0.8
            point = np.array([cx, cy, 0]) + along * u + out * surface
            if side == 1 and number == count // 2:
                door(mesh, point[:2], out, along, body_z0 - 4)
            else:
                window(mesh, point[:2], out, along, window_z)
    for side in (1, -1):
        out = along * side
        point = np.array([cx, cy, 0]) + out * (length / 2 + (surface - width / 2))
        window(mesh, point[:2], out, across, window_z, 20, 24)
    peak, roof_hull = roof(mesh, (cx, cy), along, across, length, width, top, data)
    if walls in ('stone', 'timber'):
        chimney = np.array([cx, cy]) + along[:2] * length * 0.3 + across[:2] * width * 0.18
        box_at(mesh, 'hb_stone', (chimney[0], chimney[1], (top + peak + 26) / 2), angle, (22, 22, peak + 26 - top), 2.5, 120)
        box_at(mesh, 'hb_stone', (chimney[0], chimney[1], peak + 29), angle, (28, 28, 6), 2, 120)
    body = [tuple(np.array([cx, cy, 0]) + along * sx * (length / 2 + 12) + across * sy * (width / 2 + 6) + np.array([0, 0, z]))
            for sx in (-1, 1) for sy in (-1, 1) for z in (ground, top)]
    hulls = [(body, props.CASTER_BOTH), (roof_hull, props.CASTER_BOTH)]
    return mesh, hulls, peak


# ================================================================ ограды, штабели, башня, колодец

def palisade(a, b, ground, z_top, thick, seed):
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    a = np.array(a, float)
    b = np.array(b, float)
    direction = (b - a) / np.linalg.norm(b - a)
    normal = np.array([-direction[1], direction[0]])
    length = np.linalg.norm(b - a)
    radius = thick / 2 + 1
    spacing = radius * 1.85
    count = int(length // spacing) + 1
    for number in range(count):
        point = a + direction * min(length, number * spacing + spacing / 2) + normal * random.uniform(-1.5, 1.5)
        top = z_top + random.uniform(-10, 6)
        r = radius * random.uniform(0.9, 1.08)
        log(mesh, (point[0], point[1], ground - 4), (point[0], point[1], top - r * 1.6), r, 'hb_bark', 'hb_log_end', sides=8,
            tile=72, seed=seed + number, caps=False)
        lathe_uv(mesh, 'hb_logwood', (point[0], point[1], top - r * 1.6), [(0.6, r * 1.6), (r * 0.5, r * 0.9), (r, 0.0)],
                 sides=8, tile=60)
    for z in (ground + (z_top - ground) * 0.3, ground + (z_top - ground) * 0.72):
        back = normal * -(thick / 2 + 5)
        log(mesh, (a[0] + back[0], a[1] + back[1], z), (b[0] + back[0], b[1] + back[1], z), 5, 'hb_bark', 'hb_log_end',
            sides=7, tile=72, seed=seed + 99)
    return mesh


def stone_wall(a, b, ground, z_top, thick, seed):
    """сухая кладка: ряды камней разной длины с небольшим наклоном, плиты сверху, столбы."""
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    a = np.array(a, float)
    b = np.array(b, float)
    direction = (b - a) / np.linalg.norm(b - a)
    length = np.linalg.norm(b - a)
    angle = math.degrees(math.atan2(direction[1], direction[0]))
    z = ground
    rows = []
    while z < z_top - 12:
        row_h = random.uniform(14, 19)
        rows.append((z, row_h))
        z += row_h
    for row, (z, row_h) in enumerate(rows):
        u = -random.uniform(0, 12) if row % 2 else 0
        while u < length:
            stone = random.uniform(22, 40)
            use = min(stone, length - u)
            if use < 8:
                break
            point = a + direction * (u + use / 2)
            box_at(mesh, 'hb_fieldstone', (point[0], point[1], z + row_h / 2), angle + random.uniform(-4, 4),
                   (use - 1.5, thick * random.uniform(0.85, 1.0), row_h - 1.2), 3.2, 110,
                   tilt=(random.uniform(-0.05, 0.05), random.uniform(-0.04, 0.04)))
            u += use
    cap_z = rows[-1][0] + rows[-1][1] if rows else z_top - 8
    u = 0
    while u < length:
        slab = min(random.uniform(30, 48), length - u)
        point = a + direction * (u + slab / 2)
        box_at(mesh, 'hb_fieldstone', (point[0], point[1], cap_z + 4), angle + random.uniform(-3, 3), (slab - 1, thick + 6, 8),
               3, 110)
        u += slab
    count = max(2, int(round(length / 110)) + 1)
    for number in range(count):
        point = a + direction * (length * number / (count - 1))
        for level, (z0, z1) in enumerate(((ground, cap_z - 10), (cap_z - 10, cap_z + 14))):
            box_at(mesh, 'hb_fieldstone', (point[0], point[1], (z0 + z1) / 2), angle + random.uniform(-3, 3),
                   (thick + 12, thick + 12, z1 - z0 - 1), 3.5, 110)
        box_at(mesh, 'hb_fieldstone', (point[0], point[1], cap_z + 18), angle, (thick + 18, thick + 18, 8), 3, 110)
    return mesh


def rail_fence(a, b, ground, z_top, seed):
    mesh = props.Mesh()
    a = np.array(a, float)
    b = np.array(b, float)
    length = np.linalg.norm(b - a)
    count = max(2, int(round(length / 60)) + 1)
    for number in range(count):
        point = a + (b - a) * number / (count - 1)
        log(mesh, (point[0], point[1], ground - 4), (point[0], point[1], z_top + 6), 6, 'hb_bark', 'hb_log_end', sides=7,
            tile=72, seed=seed + number)
    for z in (ground + 18, ground + (z_top - ground) * 0.78):
        log(mesh, (a[0], a[1], z), (b[0], b[1], z + 2), 4, 'hb_logwood', 'hb_log_end', sides=7, tile=96, seed=seed + 50)
    return mesh


def crates(center, size, angle, ground, z_top, seed):
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    length, width = size
    along, across, _ = frame(angle)
    height = z_top - ground
    cell = min(width, height / 2)
    count = max(1, int(round(length / cell)))
    rows = max(1, int(round(width / cell)))
    cell_l, cell_w = length / count, width / rows
    for row in range(rows):
        for number in range(count):
            point = np.array(center, float) + along[:2] * ((number + 0.5) * cell_l - length / 2) + \
                across[:2] * ((row + 0.5) * cell_w - width / 2)
            half = min(cell_l, cell_w) / 2 - 1
            lower = min(2 * half, height / 2)
            box_at(mesh, 'hb_crate', (point[0], point[1], ground + lower / 2), angle + random.uniform(-3, 3),
                   (2 * half, 2 * half, lower), 2.0, fit=True)
            if random.random() < 0.72:
                upper = half * random.uniform(0.8, 0.95)
                h = min(2 * upper, height / 2)
                box_at(mesh, 'hb_crate', (point[0] + random.uniform(-3, 3), point[1] + random.uniform(-3, 3), ground + lower + h / 2),
                       angle + random.uniform(-12, 12), (2 * upper, 2 * upper, h), 2.0, fit=True)
    return mesh


def barrel(mesh, x, y, z, radius, height):
    profile = [(radius * 0.84, height), (radius * 0.94, height * 0.82), (radius, height * 0.5), (radius * 0.94, height * 0.18),
               (radius * 0.84, 0.0)]
    lathe_uv(mesh, 'hb_barrel', (x, y, z), profile, sides=14, fit_v=True, cap_top='hb_log_end', cap_bottom='hb_log_end')


def barrels(center, size, angle, ground, z_top, seed):
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    length, width = size
    along, across, _ = frame(angle)
    radius = min(width / 2, 30) - 1
    count = max(1, int(length // (2 * radius + 2)))
    rows = max(1, int(width // (2 * radius + 2)))
    layer = (z_top - ground) / 2
    for row in range(rows):
        for number in range(count):
            point = np.array(center, float) + along[:2] * ((number + 0.5) * length / count - length / 2) + \
                across[:2] * ((row + 0.5) * width / rows - width / 2)
            barrel(mesh, point[0], point[1], ground, radius, layer)
            if random.random() < 0.65:
                barrel(mesh, point[0] + random.uniform(-2, 2), point[1] + random.uniform(-2, 2), ground + layer, radius * 0.95, layer)
    return mesh


def hay(center, size, angle, ground, z_top):
    mesh = props.Mesh()
    length, width = size
    along, across, _ = frame(angle)
    height = z_top - ground
    profile = [(width / 2, ground)] + [(math.cos(k / 8 * math.pi) * width / 2, ground + height * 0.45 + math.sin(k / 8 * math.pi) * height * 0.55)
                                       for k in range(9)] + [(-width / 2, ground)]
    extrude(mesh, 'hb_hay', np.array([center[0], center[1], 0]), along, across, profile, length / 2, tile=110, cap='hb_hay')
    return mesh


def log_pile(center, size, angle, ground, z_top, seed):
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    length, width = size
    along, across, _ = frame(angle)
    radius = 13
    rows = max(1, int((z_top - ground - 4) // (radius * 1.75)))
    for row in range(rows):
        count = max(1, int(width // (2 * radius)) - row)
        for number in range(count):
            u = (number - (count - 1) / 2) * 2 * radius
            z = ground + radius + row * radius * 1.73
            middle = np.array([center[0], center[1], z]) + across * u
            half = length / 2 + random.uniform(-8, 4)
            log(mesh, middle - along * half, middle + along * half, radius * random.uniform(0.9, 1.05), 'hb_bark', 'hb_log_end',
                sides=9, tile=72, seed=seed + row * 10 + number)
    return mesh


def tower(x, y, ground, z0, radius, height):
    mesh = props.Mesh()
    top = z0 + height
    lathe_uv(mesh, 'hb_stone', (x, y, 0), [(radius * 0.94, top), (radius, z0 + 16), (radius + 7, z0 + 10), (radius + 8, ground)],
             sides=20, tile=190)
    lathe_uv(mesh, 'hb_stone', (x, y, 0), [(radius * 0.94 + 9, top + 10), (radius * 0.94 + 10, top + 2), (radius * 0.94 - 1, top)],
             sides=20, tile=190)
    lathe_uv(mesh, 'hb_tile', (x, y, 0), [(0.5, top + 10 + radius * 1.7), (radius * 0.5, top + 10 + radius * 1.05),
                                          (radius * 0.94 + 17, top + 14), (radius * 0.94 + 18, top + 9),
                                          (radius * 0.94 + 4, top + 11)], sides=20, tile=160)
    for level_z in (z0 + height * 0.35, z0 + height * 0.7):
        for k in range(4):
            angle = math.pi / 4 + k * math.pi / 2 + (0.4 if level_z > z0 + height * 0.5 else 0)
            point = (x + math.cos(angle) * radius * 0.97, y + math.sin(angle) * radius * 0.97)
            box_at(mesh, 'hb_cave', (point[0], point[1], level_z + 15), math.degrees(angle), (6, 12, 30), 1)
            box_at(mesh, 'hb_fieldstone', (point[0] + math.cos(angle) * 2, point[1] + math.sin(angle) * 2, level_z + 33),
                   math.degrees(angle), (6, 20, 6), 1.5, 100)
    return mesh


def well(x, y, ground, z0, radius):
    mesh = props.Mesh()
    lathe_uv(mesh, 'hb_fieldstone', (x, y, 0), [(radius - 8, z0 + 10), (radius - 6, z0 + 34), (radius - 2, z0 + 36),
                                                (radius + 1, z0 + 33), (radius + 2, ground)], sides=18, tile=110)
    lathe_uv(mesh, 'hb_cave', (x, y, 0), [(0.1, z0 + 14), (radius - 8, z0 + 14)], sides=18, tile=110)
    for side in (-1, 1):
        log(mesh, (x + side * radius * 0.78, y, z0 + 30), (x + side * radius * 0.78, y, z0 + 96), 5, 'hb_bark', 'hb_log_end',
            sides=7, tile=72, seed=int(x) + side)
    log(mesh, (x - radius * 0.85, y, z0 + 74), (x + radius * 0.85, y, z0 + 74), 3.5, 'hb_logwood', 'hb_log_end', sides=7, tile=96)
    for side in (1, -1):
        profile = [(0, z0 + 120), (side * (radius * 0.9), z0 + 88), (side * (radius * 0.9 - 4), z0 + 84), (0, z0 + 114)]
        extrude(mesh, 'hb_shingle', np.array([x, y, 0]), np.array([0, 1.0, 0]), np.array([1.0, 0, 0]), profile, radius * 0.95,
                tile=150, cap='hb_shingle')
    return mesh


def rune_ring(x, y, ground, seed):
    """круг из пяти камней у выхода хода подкрепления"""
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    for k in range(5):
        angle = 2 * math.pi * k / 5 + random.uniform(-0.1, 0.1)
        props.boulder(mesh, (x + math.cos(angle) * 100, y + math.sin(angle) * 100, ground), 13, 10, random.uniform(42, 60),
                      seed + k, 6, 2, 0.25)
    return mesh
