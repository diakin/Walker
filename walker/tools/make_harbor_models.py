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


# ================================================================ неровность (05.12.2026, третья версия)
# Плавный векторный шум по мировому положению: одинаковые точки сдвигаются одинаково, поэтому
# швы деталей не расходятся. Длинные рёбра делятся сеткой, и после сдвига прямых линий нет.

_NOISE_RANDOM = np.random.default_rng(20261205)
_NOISE_PERM = np.concatenate([_NOISE_RANDOM.permutation(256)] * 2)
_NOISE_VALUES = _NOISE_RANDOM.uniform(-1.0, 1.0, (256, 3))
GRID_STEP = 30.0


def noise3(points, wavelength, shift=0.0):
    """плавный шум (n, 3) в пределах ±1 для точек (n, 3)"""
    scaled = np.asarray(points, float).reshape(-1, 3) / wavelength + shift
    base = np.floor(scaled)
    frac = scaled - base
    smooth = frac * frac * (3 - 2 * frac)
    cell = base.astype(np.int64) & 255
    result = np.zeros_like(scaled)
    for cx in (0, 1):
        wx = smooth[:, 0] if cx else 1 - smooth[:, 0]
        hx = _NOISE_PERM[(cell[:, 0] + cx) & 255]
        for cy in (0, 1):
            wy = smooth[:, 1] if cy else 1 - smooth[:, 1]
            hy = _NOISE_PERM[hx + ((cell[:, 1] + cy) & 255)]
            for cz in (0, 1):
                wz = smooth[:, 2] if cz else 1 - smooth[:, 2]
                index = _NOISE_PERM[hy + ((cell[:, 2] + cz) & 255)]
                result += (wx * wy * wz)[:, None] * _NOISE_VALUES[index]
    return result


def warp(points, amount, wavelength=90.0):
    """сдвиг точек плавным шумом: изгиб (длина волны wavelength) и мелкие неровности"""
    points = np.asarray(points, float).reshape(-1, 3)
    if amount <= 0:
        return points
    return points + amount * (0.75 * noise3(points, wavelength) + 0.35 * noise3(points, wavelength / 4.5, 17.3))


def frame(angle_degrees):
    a = math.radians(angle_degrees)
    return np.array([math.cos(a), math.sin(a), 0.0]), np.array([-math.sin(a), math.cos(a), 0.0]), np.array([0, 0, 1.0])


# ================================================================ блок с фасками

def _stops(half, bevel, step):
    """деления оси блока: край, начало фаски, равные шаги по плоской части, начало фаски, край"""
    inner = half - bevel
    count = max(1, int(math.ceil(2 * inner / step)))
    middle = np.linspace(-inner, inner, count + 1)
    if bevel < 0.05:
        return middle
    return np.concatenate([[-half], middle, [half]])


def bevel_box(mesh, material, center, axes, half, bevel=2.0, tile=128.0, fit=False, uv_offset=(0.0, 0.0), rough=None):
    """блок: середина center, оси axes (три единичных вектора), полуразмеры half; рёбра
    скруглены радиусом bevel. Грани - сетка с шагом GRID_STEP, вершины сдвинуты шумом на rough
    (по умолчанию от размера блока): рёбра и плоскости не идеально прямые. fit - рисунок
    целиком на каждую грань (ящики), иначе повтор через tile единиц."""
    ax, ay, az = [np.asarray(axis, float) for axis in axes]
    halves = np.array([max(0.6, value) for value in half])
    bevel_size = min(bevel, *(halves * 0.45))
    inner = halves - bevel_size
    stops = [_stops(value, bevel_size, GRID_STEP) for value in halves]
    if rough is None:
        rough = min(1.2, 0.2 + 0.05 * 2 * halves.min())
    center = np.asarray(center, float)
    rotation = np.stack([ax, ay, az], axis=1)          # локальное -> мир
    hx, hy, hz = halves
    for axis in range(3):
        first, second = (axis + 1) % 3, (axis + 2) % 3
        for sign in (1, -1):
            grid_a, grid_b = stops[first], stops[second]
            count_a, count_b = len(grid_a), len(grid_b)
            local = np.zeros((count_a * count_b, 3))
            aa, bb = np.meshgrid(grid_a, grid_b, indexing='ij')
            local[:, first] = aa.ravel()
            local[:, second] = bb.ravel()
            local[:, axis] = sign * halves[axis]
            clamped = np.clip(local, -inner, inner)
            offset = local - clamped
            length = np.linalg.norm(offset, axis=1, keepdims=True)
            direction = offset / np.maximum(length, 1e-9)
            rounded = clamped + direction * bevel_size if bevel_size > 0.05 else local
            normal_local = np.where(length > 1e-9, direction, 0)
            normal_local[length[:, 0] <= 1e-9, axis] = sign
            x, y, z = local[:, 0], local[:, 1], local[:, 2]
            if axis == 0:
                u, v, su, sv = y + hy, hz - z, 2 * hy, 2 * hz
            elif axis == 1:
                u, v, su, sv = x + hx, hz - z, 2 * hx, 2 * hz
            else:
                u, v, su, sv = x + hx, hy - y, 2 * hx, 2 * hy
            if fit:
                uvs = np.stack([u / su, v / sv], axis=1)
            else:
                uvs = np.stack([(u + uv_offset[0]) / tile, (v + uv_offset[1]) / tile], axis=1)
            positions = warp(center + rounded @ rotation.T, rough)
            normals = normal_local @ rotation.T
            faces = []
            for i in range(count_a - 1):
                for j in range(count_b - 1):
                    p00, p10, p11, p01 = i * count_b + j, (i + 1) * count_b + j, (i + 1) * count_b + j + 1, i * count_b + j + 1
                    if sign > 0:
                        faces += [(p00, p10, p11), (p00, p11, p01)]
                    else:
                        faces += [(p00, p11, p10), (p00, p01, p11)]
            mesh.add(material, positions, normals, faces, uvs)
    corners = np.array([[sx * hx, sy * hy, sz * hz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
    return center + corners @ rotation.T


def box_at(mesh, material, center, angle, size, bevel=2.0, tile=128.0, fit=False, tilt=None, rough=None):
    """блок по углу поворота вокруг вертикали: size - (вдоль, поперёк, высота), center - середина."""
    ax, ay, az = frame(angle)
    if tilt is not None:              # небольшой наклон (камни кладки): поворот осей
        roll, pitch = tilt
        cr, sr, cp, sp = math.cos(roll), math.sin(roll), math.cos(pitch), math.sin(pitch)
        ay, az = ay * cr + az * sr, -ay * sr + az * cr
        ax, az = ax * cp + az * sp, -ax * sp + az * cp
    return bevel_box(mesh, material, center, (ax, ay, az), (size[0] / 2, size[1] / 2, size[2] / 2), bevel, tile, fit,
                     rough=rough)


# ================================================================ бревно, профиль, тело вращения

def tube(mesh, path, radii, material, cap=None, sides=10, tile=128.0, seed=0, bumps=0.07, furrows=(0, 0.0),
         lobes=(0, 0.0, 1.0), caps=True, cap_ends=(True, True), fit_v=None, shape=None, mesh_normals=False):
    """труба по ломаной path (m, 3) с радиусами radii (m): рамки переносом вдоль оси, сечение
    неровное - шум по положению (bumps - доля радиуса), продольные борозды furrows = (число,
    глубина) с медленным закручиванием, корневые выступы lobes = (число, доля, высота спада) у
    первой точки. UV: u вдоль оси (или fit_v = (v0, v1) - длина на часть рисунка по v), v по
    обводу. shape(row, angles) - множитель радиуса по углам (срезы острия кола); mesh_normals -
    нормали по самой сетке (грани срезов читаются)."""
    path = np.asarray(path, float)
    radii = np.asarray(radii, float)
    rows = len(path)
    tangents = np.gradient(path, axis=0)
    tangents /= np.linalg.norm(tangents, axis=1, keepdims=True) + 1e-12
    helper = np.array([0, 0, 1.0]) if abs(tangents[0][2]) < 0.9 else np.array([1.0, 0, 0])
    normal = np.cross(tangents[0], helper)
    normal /= np.linalg.norm(normal)
    random = np.random.default_rng(abs(int(seed)))
    turn = random.uniform(0, 2 * math.pi)
    lengths = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    total = lengths[-1] or 1.0
    mean_radius = float(radii.mean())
    angles = turn + 2 * math.pi * np.arange(sides + 1) / sides
    positions, normals, uvs = [], [], []
    twist_phase = random.uniform(0, 2 * math.pi)
    for row in range(rows):
        tangent = tangents[row]
        normal = normal - np.dot(normal, tangent) * tangent
        normal /= np.linalg.norm(normal) + 1e-12
        binormal = np.cross(tangent, normal)
        directions = np.cos(angles)[:, None] * normal + np.sin(angles)[:, None] * binormal
        base = path[row] + directions * radii[row]
        factor = 1 + bumps * noise3(base, max(6.0, radii[row] * 1.6), 3.1)[:, 0]
        if furrows[0]:
            twist = lengths[row] / max(40.0, mean_radius * 12) + twist_phase
            factor -= furrows[1] * np.abs(np.cos(furrows[0] * (angles + twist) / 2)) ** 6
        if lobes[0]:
            fall = math.exp(-lengths[row] / lobes[2])
            factor += lobes[1] * fall * np.maximum(0, np.cos(lobes[0] * (angles - turn * 0.7))) ** 2
        if shape is not None:
            factor = factor * shape(row, angles - turn)
        ring = path[row] + directions * (radii[row] * factor)[:, None]
        ring[-1] = ring[0]
        positions.append(ring)
        normals.append(directions)
        for column in range(sides + 1):
            around = column / sides * (1 if fit_v else 2 * math.pi * mean_radius / tile)
            uvs.append((around, fit_v[0] + (fit_v[1] - fit_v[0]) * lengths[row] / total) if fit_v
                       else (lengths[row] / tile, around))
    positions = np.concatenate(positions)
    faces = []
    for row in range(rows - 1):
        for column in range(sides):
            a = row * (sides + 1) + column
            b, c, d = a + 1, a + sides + 2, a + sides + 1
            faces += [(a, b, c), (a, c, d)]
    normals = np.concatenate(normals)
    if mesh_normals:
        normals = props.vertex_normals(positions, np.array(faces))
    mesh.add(material, positions, normals, faces, uvs)
    if caps and cap:
        for row, sign, wanted in ((rows - 1, 1, cap_ends[1]), (0, -1, cap_ends[0])):
            if not wanted:
                continue
            ring = positions[row * (sides + 1):row * (sides + 1) + sides]
            middle = ring.mean(axis=0)
            points = np.concatenate([[middle], ring])
            ring_uv = [(0.5, 0.5)] + [(0.5 + 0.46 * math.cos(angle), 0.5 + 0.46 * math.sin(angle)) for angle in angles[:sides]]
            cap_faces = [(0, k, k % sides + 1) if sign > 0 else (0, k % sides + 1, k) for k in range(1, sides + 1)]
            mesh.add(cap, points, [tangents[row] * sign] * len(points), cap_faces, ring_uv)
    return positions


def log(mesh, start, end, radius, material='hb_logwood', cap='hb_log_end', sides=12, tile=128.0, radius_end=None,
        seed=0, caps=True, bend=None, bumps=0.08):
    """бревно: лёгкий изгиб (bend - отклонение оси, по умолчанию треть радиуса), толщина
    меняется по длине, сечение неровное; волокна вдоль (u по длине), торцы - кольца."""
    start = np.asarray(start, float)
    end = np.asarray(end, float)
    radius_end = radius if radius_end is None else radius_end
    length = np.linalg.norm(end - start)
    rows = max(3, int(math.ceil(length / 18)) + 1)
    share = np.linspace(0, 1, rows)
    path = start + (end - start) * share[:, None]
    bend = radius * 0.35 if bend is None else bend
    shift = (abs(int(seed)) % 997) * 0.37
    sway = noise3(path, max(60.0, length * 0.6), shift) * bend
    axis = (end - start) / (length + 1e-9)
    sway -= (sway @ axis)[:, None] * axis
    path = path + sway * np.sin(math.pi * share)[:, None] ** 0.5
    radii = (radius + (radius_end - radius) * share) * (1 + 0.07 * noise3(path, 50.0, shift + 5)[:, 0])
    tube(mesh, path, radii, material, cap, sides=sides, tile=tile, seed=seed, bumps=bumps, caps=caps)


def densify(points, step=GRID_STEP, closed=False):
    """вставка точек на длинных отрезках ломаной (после сдвига шумом отрезки не прямые)"""
    points = [tuple(map(float, point)) for point in points]
    result = []
    count = len(points)
    for index in range(count if closed else count - 1):
        first, second = np.array(points[index]), np.array(points[(index + 1) % count])
        pieces = max(1, int(math.ceil(np.linalg.norm(second - first) / step)))
        for piece in range(pieces):
            result.append(tuple(first + (second - first) * piece / pieces))
    if not closed:
        result.append(points[-1])
    return result


def extrude(mesh, material, origin, along, across, profile, half_length, tile=128.0, cap=None, smooth_angle=40.0,
            rough=1.0):
    """выпуклый профиль [(a, z)] (a - вдоль across, z - мировая высота) вытянут вдоль along на
    ±half_length. UV: u - вдоль, v - по обводу профиля. Рёбра с поворотом меньше smooth_angle
    сглажены (скруглённый край читается округлым)."""
    origin = np.asarray(origin, float)
    along = np.asarray(along, float)
    across = np.asarray(across, float)
    profile = densify(profile, closed=True)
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
    steps = np.linspace(-half_length, half_length, max(1, int(math.ceil(2 * half_length / GRID_STEP))) + 1)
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
            for w in steps:
                positions.append(world(a, z, w))
                normals.append(n)
                uvs.append(((w + half_length) / tile, s / tile))
        # первая строка - p0 по шагам вдоль, вторая - p1; наружу - против часовой
        along_count = len(steps)
        for k in range(along_count - 1):
            p0, p0n, p1, p1n = base + k, base + k + 1, base + along_count + k, base + along_count + k + 1
            faces += [(p0, p1, p1n), (p0, p1n, p0n)]
        perimeter += edge
    mesh.add(material, warp(positions, rough), normals, faces, uvs)
    if cap:
        for sign in (1, -1):
            ring = warp([world(a, z, sign * half_length) for a, z in profile], rough)
            ring_uv = [(a / tile, -z / tile) for a, z in profile]
            cap_faces = [(0, k, k + 1) if sign > 0 else (0, k + 1, k) for k in range(1, count - 1)]
            mesh.add(cap, ring, [along * sign] * count, cap_faces, ring_uv)


def lathe_uv(mesh, material, center, profile, sides=16, tile=128.0, fit_v=False, cap_top=None, cap_bottom=None,
             rough=0.6):
    """тело вращения: profile - (радиус, высота над center) сверху вниз; UV: u по окружности,
    v по образующей (fit_v - вся высота на один рисунок: обручи бочки)."""
    center = np.asarray(center, float)
    profile = densify(profile)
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
    mesh.add(material, warp(positions, rough), normals, faces, uvs)
    for material_cap, (radius, height), sign in ((cap_top, profile[0], 1), (cap_bottom, profile[-1], -1)):
        if material_cap and radius > 0.01:
            ring, ring_uv = [center + np.array([0, 0, height])], [(0.5, 0.5)]
            for column in range(sides):
                angle = 2 * math.pi * column / sides
                ring.append(center + np.array([math.cos(angle) * radius, math.sin(angle) * radius, height]))
                ring_uv.append((0.5 + 0.46 * math.cos(angle), 0.5 + 0.46 * math.sin(angle)))
            ring = warp(ring, rough)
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

def trunk_path(x, y, base_z, top_z, lean, wander, seed, step=10.0):
    """ось ствола: наклон lean к верху и плавные изгибы wander (у земли ноль)"""
    random = np.random.default_rng(seed)
    rows = max(4, int(math.ceil((top_z - base_z) / step)) + 1)
    share = np.linspace(0, 1, rows)
    angle = random.uniform(0, 2 * math.pi)
    path = np.stack([np.full(rows, x), np.full(rows, y), base_z + (top_z - base_z) * share], axis=1)
    path[:, 0] += math.cos(angle) * lean * share ** 1.4
    path[:, 1] += math.sin(angle) * lean * share ** 1.4
    sway = noise3(path, max(40.0, (top_z - base_z) * 0.7), (seed % 991) * 0.31) * wander
    sway[:, 2] = 0
    return path + sway * share[:, None] ** 0.8, share


def bent_limb(start, end, lift, wander, seed, rows=9):
    """ветвь: дуга от start к end (середина приподнята на lift), с плавными изгибами"""
    start = np.asarray(start, float)
    end = np.asarray(end, float)
    share = np.linspace(0, 1, rows)
    control = (start + end) / 2 + np.array([0, 0, lift])
    path = ((1 - share) ** 2)[:, None] * start + (2 * share * (1 - share))[:, None] * control + (share ** 2)[:, None] * end
    sway = noise3(path, 45.0, (seed % 977) * 0.53) * wander
    return path + sway * np.sin(math.pi * share)[:, None], share


def fir(x, y, ground, height, seed):
    """ель (как на образце): ствол с корой, ярусы веток-карточек вниз-наружу, к верху короче;
    внутри тёмный конус хвои; верхушка - пучок вертикальных карточек."""
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    trunk = height * 0.045
    path, share = trunk_path(x, y, ground - 4, ground + height * 0.93, height * 0.012, trunk * 0.6, seed)
    radii = trunk * (1 - 0.75 * share) * (1 + 0.5 * np.exp(-share / 0.04))
    tube(mesh, path, radii, 'hb_bark', sides=10, tile=72, seed=seed, bumps=0.05, furrows=(7, 0.05),
         lobes=(5, 0.3, height * 0.05), caps=False)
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
    """лиственное дерево: ствол с корой - изгибы, корневые выступы, продольные борозды; ветви
    дугами к кроне; крона - грозди листвы-карточки по всей поверхности неровного эллипсоида
    (снизу площе), внутри неровные тёмные комья листвы."""
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    trunk = height * 0.07
    path, share = trunk_path(x, y, ground - 4, ground + height * 0.47, height * 0.04, trunk * 0.9, seed)
    radii = trunk * (1 - 0.32 * share) * (1 + 0.45 * np.exp(-share / 0.07))
    tube(mesh, path, radii, 'hb_bark', sides=14, tile=72, seed=seed, bumps=0.06, furrows=(9, 0.07),
         lobes=(5, 0.4, height * 0.07), caps=False)
    top = path[-1]
    crown = np.array([top[0] + random.uniform(-6, 6), top[1] + random.uniform(-6, 6), ground + height * 0.68])
    radii_crown = np.array([height * 0.36, height * 0.36, height * 0.27]) * random.uniform(0.92, 1.08)
    limbs = 6
    for k in range(limbs):
        angle = 2 * math.pi * k / limbs + random.uniform(-0.35, 0.35)
        start_row = len(path) - 1 - random.integers(0, 3)
        start = path[start_row] - np.array([0, 0, 4])
        reach = random.uniform(0.5, 0.75)
        tip = crown + np.array([math.cos(angle) * radii_crown[0] * reach, math.sin(angle) * radii_crown[1] * reach,
                                random.uniform(-20, 30)])
        limb, limb_share = bent_limb(start, tip, random.uniform(10, 30), trunk * 0.5, seed + k)
        limb_radius = trunk * random.uniform(0.38, 0.48) * (1 - 0.75 * limb_share)
        tube(mesh, limb, limb_radius, 'hb_bark', sides=8, tile=72, seed=seed + k, bumps=0.06, furrows=(5, 0.05), caps=False)
        for twig in range(2):                      # тонкие ветки от середины ветви
            middle = limb[int(len(limb) * random.uniform(0.45, 0.7))]
            turn = angle + random.uniform(-0.9, 0.9)
            end = crown + np.array([math.cos(turn) * radii_crown[0] * 0.85, math.sin(turn) * radii_crown[1] * 0.85,
                                    random.uniform(-25, 15)])
            twig_path, twig_share = bent_limb(middle, end, random.uniform(5, 15), trunk * 0.3, seed + 40 + k * 3 + twig, rows=6)
            tube(mesh, twig_path, trunk * 0.16 * (1 - 0.7 * twig_share), 'hb_bark', sides=6, tile=72, seed=seed + k + twig,
                 bumps=0.05, caps=False)
    # тёмные неровные комья листвы внутри
    for k in range(5):
        center = crown + random.uniform(-0.35, 0.35, 3) * radii_crown * np.array([1, 1, 0.7])
        size = radii_crown * random.uniform(0.42, 0.55)
        points, faces = props.icosphere(2)
        points = points * size + center
        points = points + (points - center) * 0.3 * noise3(points, size.mean() * 0.8, k * 7.1)[:, :1]
        mesh.add('hb_leaves', points, props.vertex_normals(points, faces), faces)

    def normal_of(point):
        offset = (point - crown) / radii_crown
        return offset / (np.linalg.norm(offset) + 1e-9)
    # грозди по всей поверхности: снизу крона площе
    lumps = [random.normal(0, 1, 3) for _ in range(8)]
    count = 240
    for _ in range(count):
        direction = random.normal(0, 1, 3)
        direction /= np.linalg.norm(direction)
        bump = 1 + 0.16 * max(np.dot(direction, lump / np.linalg.norm(lump)) for lump in lumps)
        depth = random.uniform(0.74, 1.03) * bump
        scale = radii_crown * (np.array([1, 1, 0.62]) if direction[2] < 0 else 1)
        center = crown + direction * scale * depth
        size = height * random.uniform(0.18, 0.28)
        helper = np.array([0, 0, 1.0]) if abs(direction[2]) < 0.9 else np.array([1.0, 0, 0])
        tangent = np.cross(direction, helper)
        tangent /= np.linalg.norm(tangent)
        bitangent = np.cross(direction, tangent)
        spin = random.uniform(0, 2 * math.pi)
        axis_u = tangent * math.cos(spin) + bitangent * math.sin(spin)
        axis_v = np.cross(direction, axis_u)
        card(mesh, 'hb_oakleaves', center - axis_u * size / 2, axis_u, axis_v, size, size, normal_of)
    hull = [tuple(crown + radii_crown * np.array([math.cos(a) * math.cos(b), math.sin(a) * math.cos(b), math.sin(b)]) * 1.05)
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
    # сердцевина меньше и неровная (раньше гладкий многогранник был виден снаружи)
    points, faces = props.icosphere(2)
    core = points * np.array([size * 0.24, size * 0.24, height * 0.26]) + center
    core = core + (core - center) * 0.3 * noise3(core, size * 0.3, seed % 97 * 0.7)[:, :1]
    if kind != 'fern':                    # у низкого куста сердцевина торчала тёмным диском
        mesh.add('hb_needles' if kind == 'mugo' else 'hb_leaves', core, props.vertex_normals(core, faces), faces)
    # 06.12.2026: грозди по всему куполу куста, края торчат наружу - силуэт рваный, не круглый
    if kind != 'fern':
        radii = np.array([size * 0.42, size * 0.42, height * 0.5])
        for _ in range(30 if kind == 'shrub' else 26):
            direction = random.normal(0, 1, 3)
            direction[2] = abs(direction[2]) * 0.9 + 0.1
            direction /= np.linalg.norm(direction)
            middle = center + direction * radii * random.uniform(0.75, 1.1)
            cluster = size * random.uniform(0.28, 0.4)
            helper = np.array([0, 0, 1.0]) if abs(direction[2]) < 0.9 else np.array([1.0, 0, 0])
            tangent = np.cross(direction, helper)
            tangent /= np.linalg.norm(tangent)
            spin = random.uniform(0, 2 * math.pi)
            axis_u = tangent * math.cos(spin) + np.cross(direction, tangent) * math.sin(spin)
            axis_v = np.cross(direction, axis_u)
            card(mesh, material, middle - axis_u * cluster / 2, axis_u, axis_v, cluster, cluster, normal_of)
    count = 16 if kind != 'fern' else 20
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
                cap=material, rough=2.2 if thatch else 1.2)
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
                    log(mesh, start, end, r * random.uniform(0.92, 1.08), 'hb_logwood', 'hb_log_end', sides=10, tile=128,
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
    """частокол (по образцу): ошкуренные колья вплотную, толщиной около седьмой части высоты,
    высота и наклон немного разные; острие - 4-6 плоских срезов топора, вершина не по оси;
    рисунок на весь кол - снизу тёмная мокрая полоса; сзади две жерди."""
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    a = np.array(a, float)
    b = np.array(b, float)
    direction = (b - a) / np.linalg.norm(b - a)
    normal = np.array([-direction[1], direction[0]])
    length = np.linalg.norm(b - a)
    radius = min(9.0, max(6.0, (z_top - ground) / 15))
    spacing = radius * 2.02
    count = int(length // spacing) + 1
    for number in range(count):
        r = radius * random.uniform(0.85, 1.15)
        point = a + direction * min(length, number * spacing + spacing / 2) + normal * random.uniform(-1.5, 1.5)
        top = z_top + random.uniform(-12, 8)
        tip_length = r * random.uniform(2.4, 3.4)
        lean = np.append(random.uniform(-3, 3, 2), 0)
        bottom = np.array([point[0], point[1], ground - 6])
        tip_start = np.array([point[0], point[1], top - tip_length]) + lean * 0.85
        side_angle = random.uniform(0, 2 * math.pi)
        apex = np.array([point[0], point[1], top]) + lean + np.array([math.cos(side_angle), math.sin(side_angle), 0]) * r * 0.3
        tip_rows = 6
        shaft_rows = max(3, int(math.ceil((tip_start[2] - bottom[2]) / 14)))
        path = np.concatenate([apex + (tip_start - apex) * np.linspace(0, 1, tip_rows + 1)[:-1, None],
                               tip_start + (bottom - tip_start) * np.linspace(0, 1, shaft_rows + 1)[:, None]])
        radii = np.full(len(path), r)
        facets = int(random.integers(4, 7))
        facet_angles = random.uniform(0, 2 * math.pi) + 2 * math.pi * np.arange(facets) / facets + random.uniform(-0.3, 0.3, facets)
        facet_lengths = tip_length * random.uniform(0.85, 1.15, facets)

        def cut(row, angles, facet_angles=facet_angles, facet_lengths=facet_lengths):
            if row >= tip_rows:
                return np.ones_like(angles)
            from_apex = tip_length * row / tip_rows
            limit = np.ones_like(angles)
            for facet_angle, facet_length in zip(facet_angles, facet_lengths):
                cosine = np.cos(angles - facet_angle)
                allowed = np.where(cosine > 0.05, (from_apex / facet_length) / np.maximum(cosine, 0.05), 9.0)
                limit = np.minimum(limit, allowed)
            return np.maximum(limit, 0.02)
        total = np.linalg.norm(np.diff(path, axis=0), axis=1).sum()
        tube(mesh, path, radii, 'hb_stake', sides=11, seed=seed + number, bumps=0.06, caps=False,
             fit_v=(0.0, min(1.0, total / 130.0)), shape=cut, mesh_normals=True)
    for z in (ground + (z_top - ground) * 0.25, ground + (z_top - ground) * 0.62):
        back = normal * -(radius + 4.5)
        log(mesh, (a[0] + back[0], a[1] + back[1], z), (b[0] + back[0], b[1] + back[1], z + random.uniform(-3, 3)), 4.5,
            'hb_logwood', 'hb_log_end', sides=9, tile=96, seed=seed + 99 + int(z))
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
    """стог (06.12.2026): продолговатый купол, бока и торцы скруглены (раньше был свод без
    торцов), низ чуть шире и уходит в землю; поверхность бугристая, рисунок соломы вдоль."""
    mesh = props.Mesh()
    length, width = size
    along, across, _ = frame(angle)
    height = z_top - ground
    points, faces = props.icosphere(3)
    local = points * np.array([length / 2, width / 2, height])
    local[:, 2] = np.where(local[:, 2] < 0, local[:, 2] * 0.15, local[:, 2])     # низ в землю
    bulge = 1 + 0.12 * np.clip(1 - local[:, 2] / height, 0, 1)                  # снизу шире
    local[:, 0] *= bulge
    local[:, 1] *= bulge
    world = (np.array([center[0], center[1], ground - 2]) + local[:, :1] * along + local[:, 1:2] * across
             + local[:, 2:3] * np.array([0, 0, 1.0]))
    world = warp(world, 3.0, 40.0)
    uvs = np.stack([local[:, 0] / 110, np.arctan2(local[:, 2], local[:, 1]) * width / 2 / 110], axis=1)
    mesh.add('hb_hay', world, props.vertex_normals(world, faces), faces, uvs)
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
