"""Карта WALKER «Орбитальная верфь» (wk_orbital) для захвата маяков (g_gametype 8), 05.12.2026.

python3 walker/tools/make_map_orbital.py <данные игры> <папка компиляции .../quake*/basewalker>

Станция в открытом космосе в духе терран StarCraft: стальные палубы, тяжёлые постройки с
жёлто-чёрными полосами, тёплые окна, ракетные башни. Внизу за краем станции — планета, вокруг
звёзды. Поле не квадратное: край станции — многоугольник с ограждением. Две высоты: нижняя палуба
и верхние палубы на 128 выше (пандусы наверх, спрыгнуть можно с любого края без ограждения).
Расстановка и баланс — orbital_layout.py и orbital_balance.py; постройки и текстуры —
make_orbital_props.py.

Рельефа нет: палубы — браши, затенение у оснований построек и стен палуб считается здесь по
формам теней и ложится на палубы отдельной картой (ступень шейдера в мировых координатах).

Сборка: walker/tools/build_orbital.sh <q3map> <bspc>.
"""
import math, os, re, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_map_beacons as mb          # подключает make_map_islands (sys.argv) и make_props
import orbital_layout as lay
import make_orbital_props as op
import make_spires_props as sp
isl = mb.isl
props = mb.props

NAV = os.environ.get('WALKER_NAV') == '1'

mb.MAP = 'wk_orbital'
mb.TITLE = 'Orbital Yard'
mb.SHADER_FILE = 'walker_orbital'
mb.PLAY = lay.PLAY
mb.HALF = lay.HALF
mb.BASE_Z = lay.BASE_Z
mb.BEACON_RADIUS = lay.BEACON_RADIUS
mb.INTERMISSION = ('-1300 -1300 700', '25 45 0')
mb.BARRIER = 0
mb.AMBIENT = 12
mb.SUN_SHADOW = 0.55

isl.MAP_NAME = mb.MAP
isl.HALF_X = isl.HALF_Y = lay.HALF
isl.PLAY_X = isl.PLAY_Y = lay.PLAY

SUN = (1.0, 0.95, 0.86, 120, 140, 40)   # цвет, яркость, азимут, высота (q3map_sun)
WORLD_COLOR = '0.62 0.72 1.0'           # рассеянный свет q3map: холодный
SKY_COLOR = '0.55 0.66 1.0'             # свет неба: build_orbital.sh -skycolor
SHEEN = {op.STEEL: 0.35, op.STEEL_DARK: 0.3}
GLINT = {op.STEEL: 0.3, op.STEEL_DARK: 0.25}
DECK, DECK_HIGH, WALL, HULL = 'or_deck', 'or_deck_hi', 'or_wall', 'or_hull'
LAMP_COLOR = (1.0, 0.78, 0.5)

isl.SKY_SHADER = 'orbital_sky'
isl.EXTRA_DEFINED.update({'textures/walker/orbital_sky', f'textures/walker/{DECK}', f'textures/walker/{DECK_HIGH}'})
isl.BAKED_SUN_SHADOW |= {op.STEEL, op.STEEL_DARK, op.HAZARD, op.RUST, 'hazard', 'metal_rust', 'metal_panel',
                         'container_red', 'container_blue', 'container_orange'}
isl.LIGHTMAP_SAMPLE_SIZE.update({WALL: 8, HULL: 16})
_original_scale = isl.texture_scale


def texture_scale(shader):
    name = shader.split('/')[-1]
    if name in (DECK, DECK_HIGH, WALL, HULL):
        return 0.5
    return _original_scale(shader)


isl.texture_scale = texture_scale


# ================================================================ выпуклые части многоугольника

def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def ccw(points):
    area = sum(points[index][0] * points[(index + 1) % len(points)][1] - points[(index + 1) % len(points)][0] * points[index][1]
               for index in range(len(points)))
    return list(points) if area > 0 else list(reversed(points))


def _convex(points):
    count = len(points)
    return all(_cross(points[index], points[(index + 1) % count], points[(index + 2) % count]) > -1e-6 for index in range(count))


def convex_parts(polygon):
    """разбиение многоугольника (против часовой) на выпуклые части: треугольники отсечением
    ушей, затем слияние соседних, пока объединение выпуклое (Хертель — Мельхорн)."""
    points = [tuple(map(float, point)) for point in ccw(polygon)]
    indices = list(range(len(points)))
    triangles = []
    guard = 0
    while len(indices) > 3 and guard < 10000:
        guard += 1
        for position in range(len(indices)):
            a, b, c = indices[position - 1], indices[position], indices[(position + 1) % len(indices)]
            if _cross(points[a], points[b], points[c]) <= 1e-9:
                continue
            if any(_cross(points[a], points[b], points[other]) >= 0 and _cross(points[b], points[c], points[other]) >= 0 and
                   _cross(points[c], points[a], points[other]) >= 0 for other in indices if other not in (a, b, c)):
                continue
            triangles.append([a, b, c])
            indices.pop(position)
            break
    triangles.append(indices[:])
    parts = [list(triangle) for triangle in triangles]
    merged = True
    while merged:
        merged = False
        for first in range(len(parts)):
            for second in range(first + 1, len(parts)):
                shared = _shared_edge(parts[first], parts[second])
                if shared is None:
                    continue
                union = _join(parts[first], parts[second], shared)
                if _convex([points[index] for index in union]):
                    parts[first] = union
                    parts.pop(second)
                    merged = True
                    break
            if merged:
                break
    return [[points[index] for index in part] for part in parts]


def _shared_edge(first, second):
    for index in range(len(first)):
        a, b = first[index], first[(index + 1) % len(first)]
        for other in range(len(second)):
            if second[other] == b and second[(other + 1) % len(second)] == a:
                return index, other
    return None


def _join(first, second, shared):
    index, other = shared
    # first: ... a b ...; second: ... b a ...; объединение: first до a, затем second после a до b
    rotated_first = first[index + 1:] + first[:index + 1]          # начинается с b, кончается a
    rotated_second = second[other + 1:] + second[:other + 1]       # начинается с a, кончается b
    return rotated_first + rotated_second[1:-1]


def on_edge_of(polygon, first, second, tolerance=6.0):
    """лежит ли отрезок на краю многоугольника (середина и концы близко к одной стороне)."""
    for index in range(len(polygon)):
        ax, ay = polygon[index]
        bx, by = polygon[(index + 1) % len(polygon)]
        length = math.hypot(bx - ax, by - ay)
        if length < 1e-6:
            continue
        ok = True
        for px, py in (first, second, ((first[0] + second[0]) / 2, (first[1] + second[1]) / 2)):
            t = ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / length ** 2
            distance = abs((px - ax) * (by - ay) - (py - ay) * (bx - ax)) / length
            if not (-0.01 <= t <= 1.01 and distance < tolerance):
                ok = False
                break
        if ok:
            return True
    return False


# ================================================================ палубы, пандусы, край

def deck_prism(polygon, z_bottom, z_top, top, sides, bevel_sides, top_scale=None):
    """выпуклая призма палубы: у каждой стороны свой шейдер; фаска только у внешних сторон
    (у внутренних — стыки частей одной палубы — фаски нет, иначе на полу были бы канавки)."""
    brush = isl.Brush(True)
    polygon = [(int(round(x)), int(round(y))) for x, y in polygon]
    top_points = [(polygon[0][0], polygon[0][1], z_top), (polygon[1][0], polygon[1][1], z_top), (polygon[2][0], polygon[2][1], z_top)]
    brush.face(top_points, isl.tex(top), (0, 0), top_scale)
    brush.face([(0, 0, z_bottom), (1, 0, z_bottom), (0, 1, z_bottom)], isl.CAULK)
    count = len(polygon)
    normals = []
    for index in range(count):
        ax, ay = polygon[index]
        bx, by = polygon[(index + 1) % count]
        brush.face([(ax, ay, z_bottom), (bx, by, z_bottom), (bx, by, z_bottom + 64)], isl.tex(sides[index]))
        normal = np.array([by - ay, -(bx - ax), 0.0])
        normals.append(normal / np.linalg.norm(normal))
    radius = min(6.0, (z_top - z_bottom) / 3)
    top_normal = np.array([0, 0, 1.0])
    for index in range(count):
        ax, ay = polygon[index]
        if bevel_sides[index]:
            for points in isl.bevel_planes(top_normal, normals[index], (ax, ay, z_top), radius):
                brush.face(points, isl.tex(sides[index]))
        if bevel_sides[index] and bevel_sides[index - 1]:
            for points in isl.bevel_planes(normals[index - 1], normals[index], (ax, ay, z_bottom), radius):
                brush.face(points, isl.tex(sides[index]))
    center_x = sum(point[0] for point in polygon) / count
    center_y = sum(point[1] for point in polygon) / count
    isl.BRUSHES.append((brush, (center_x, center_y, (z_bottom + z_top) / 2)))


def deck(polygon, z_bottom, z_top, top, side):
    """палуба любой формы: выпуклые части, внешние стороны — side с фаской, стыки — caulk."""
    outline = ccw(polygon)
    for part in convex_parts(outline):
        sides, bevels = [], []
        for index in range(len(part)):
            first, second = part[index], part[(index + 1) % len(part)]
            exterior = on_edge_of(outline, first, second, 2.0)
            sides.append(side if exterior else isl.CAULK)
            bevels.append(exterior)
        deck_prism(part, z_bottom, z_top, top, sides, bevels)
        props.caster([(x, y, z) for x, y in part for z in (z_bottom, z_top)])


def ramps():
    for name, x, y, azimuth, width in lay.RAMPS:
        corners, down = lay.ramp_quad(name, x, y, azimuth, width)
        polygon = ccw(corners)
        inner_a, inner_b, outer_a = corners[0], corners[1], corners[2]
        top_points = [(inner_a[0], inner_a[1], lay.HIGH_Z), (outer_a[0], outer_a[1], lay.BASE_Z), (inner_b[0], inner_b[1], lay.HIGH_Z)]
        first, second, third = (np.array(point) for point in top_points)
        if np.cross(second - first, third - first)[2] < 0:
            top_points = [top_points[0], top_points[2], top_points[1]]
        isl.add_prism([(round(px), round(py)) for px, py in polygon], lay.BASE_Z - 8, None, DECK_HIGH, WALL,
                      top_points=[(round(px), round(py), pz) for px, py, pz in top_points])
        # полосы по бокам пандуса
        mesh = props.Mesh()
        side = np.array([-down[1], down[0]])
        for sign in (-1, 1):
            start = np.array([x, y]) + side * sign * (width / 2 - 8)
            end = start + np.array(down) * lay.RAMP_LENGTH
            points = []
            for t in np.linspace(0, 1, 9):
                spot = start + (end - start) * t
                points.append((spot[0], spot[1], lay.HIGH_Z - lay.HIGH * t + 1))
            for first, second in zip(points, points[1:]):
                props.beam(mesh, op.HAZARD, first, second, 8, 2)
        props.add_prop(f'ramp_{name}_{round(x)}_{round(y)}', mesh)


def edge_segments(polygon, step=640):
    """стороны многоугольника, разбитые на куски не длиннее step (модели не больше 1000)."""
    result = []
    count = len(polygon)
    for index in range(count):
        first = np.array(polygon[index], dtype=float)
        second = np.array(polygon[(index + 1) % count], dtype=float)
        pieces = max(1, int(math.ceil(np.linalg.norm(second - first) / step)))
        for piece in range(pieces):
            result.append((first + (second - first) * piece / pieces, first + (second - first) * (piece + 1) / pieces))
    return result


LIGHTS = []


def outer_edge():
    """край станции: ограждение, фонари, невидимая стена; ограждения верхних палуб."""
    outline = ccw(lay.PLATFORM)
    rails_done = 0
    for index, (first, second) in enumerate(edge_segments(outline)):
        z = lay.HIGH_Z if lay.floor_at(*((first + second) / 2 + _inward(outline, first, second) * 40)) > lay.BASE_Z + 1 else lay.BASE_Z
        mesh = props.Mesh()
        direction = (second - first) / np.linalg.norm(second - first)
        inward = _inward(outline, first, second)
        start, end = first + inward * 10, second + inward * 10
        props.railing(mesh, [start, end], z, 40, 64, op.STEEL_DARK)
        props.add_prop(f'rail_{rails_done}', mesh)
        rails_done += 1
        if index % 2 == 0:
            lamp_spot = (first + second) / 2 + inward * 18
            lamp, lights = props.lamp_post((lamp_spot[0], lamp_spot[1], z), z + 120, inward)
            props.add_prop(f'lamp_{index}', lamp)
            for light in lights:
                LIGHTS.append((light[0], light[1], light[2] - 6, 220, LAMP_COLOR))
        # невидимая стена снаружи
        outward = -inward
        quad = [first - direction * 20, second + direction * 20, second + direction * 20 + outward * 48, first - direction * 20 + outward * 48]
        isl.add_prism(ccw([tuple(point) for point in quad]), lay.BASE_Z - 80, 1400, 'common/clip', 'common/clip', 'common/clip')
    for rail_index, rail in enumerate(lay.DECK_RAILS):
        mesh = props.Mesh()
        props.railing(mesh, rail, lay.HIGH_Z, 40, 64, op.STEEL_DARK)
        props.add_prop(f'deck_rail_{rail_index}', mesh)
        for first, second in zip(rail, rail[1:]):
            first, second = np.array(first, float), np.array(second, float)
            direction = (second - first) / np.linalg.norm(second - first)
            normal = np.array([-direction[1], direction[0]])
            quad = [first + normal * 10, second + normal * 10, second - normal * 10, first - normal * 10]
            isl.add_prism(ccw([tuple(point) for point in quad]), lay.HIGH_Z - 4, lay.HIGH_Z + 400, 'common/clip', 'common/clip', 'common/clip')


def _inward(outline, first, second):
    direction = (second - first) / np.linalg.norm(second - first)
    return np.array([-direction[1], direction[0]])         # обход против часовой: внутрь слева


def deck_kerbs():
    """полосы предупреждения по краю верхних палуб (кроме сторон на краю станции)."""
    platform = ccw(lay.PLATFORM)
    count = 0
    for name in lay.DECKS:
        outline = ccw(lay.deck_polygon(name))
        for first, second in edge_segments(outline, 600):
            if on_edge_of(platform, tuple(first), tuple(second), 30):
                continue
            direction = (second - first) / np.linalg.norm(second - first)
            inward = np.array([-direction[1], direction[0]])
            mesh = props.Mesh()
            a, b = first + inward * 9, second + inward * 9
            props.beam(mesh, op.HAZARD, (a[0], a[1], lay.HIGH_Z + 1), (b[0], b[1], lay.HIGH_Z + 1), 12, 2)
            props.add_prop(f'kerb_{count}', mesh)
            count += 1


def keel():
    """конструкции под станцией (видны за краем): киль, балки, двигатели."""
    hull = HULL
    deck(lay.octagon(0, 0, 1100, 8), -520, lay.BASE_Z - 64, hull, hull)
    deck(lay.octagon(0, 0, 600, 8), -900, -520, hull, hull)
    for angle in (30, 150, 210, 330):
        turn = math.radians(angle)
        x, y = math.cos(turn) * 1250, math.sin(turn) * 1250
        mesh = props.Mesh()
        top = lay.BASE_Z - 64
        props.cylinder(mesh, op.STEEL_DARK, (x, y, top), (x, y, top - 260), 90, 16)
        props.cylinder(mesh, op.STEEL, (x, y, top - 260), (x, y, top - 330), 110, 16, radius_end=80)
        props.cylinder(mesh, op.GLOW_BLUE, (x, y, top - 332), (x, y, top - 336), 78, 16)
        props.add_prop(f'engine_{angle}', mesh)


# ================================================================ маяки и постройки

def beacon_pad(letter, x, y):
    floor = lay.floor_at(x, y)
    radius = lay.BEACON_RADIUS
    pad = isl.polygon_regular(x, y, radius, 24)
    scale = 2 * radius / 228
    shift = (128 - x / scale, 128 + y / scale)
    isl.add_prism(pad, floor - 8, floor + 3, f'or_beacon_{letter}', op.STEEL_DARK, isl.CAULK, True, None, shift, scale)
    return floor + 3


def lod_prop(name, build):
    near = build(True)
    props._caster_pause[0] = 1
    far = build(False)
    props._caster_pause[0] = 0
    props.add_lod_prop(name, near, far)


def clip_footprint(shape, data, height, floor):
    if shape == 'circle':
        x, y, radius = data
        polygon = isl.polygon_regular(x, y, radius - 2, 8)
    else:
        polygon = ccw([tuple(point) for point in op.inset(np.array(ccw(data)), 2)])
    isl.add_prism(polygon, floor - 8, floor + height - 2, 'clip_solid', 'clip_solid', 'clip_solid')


def buildings():
    for index, item in enumerate(lay.BUILDINGS):
        kind, x, y = item[0], item[1], item[2]
        floor = lay.floor_at(x, y)
        name = f'{kind}_{index}'
        if kind == 'hub':
            _, _, _, half, height, turn = item
            lod_prop(name, lambda detail: op.hub(x, y, floor, half, height, turn, detail))
        elif kind == 'hangar':
            _, _, _, length, width, height, turn = item
            lod_prop(name, lambda detail: op.hangar(x, y, floor, length, width, height, turn, detail))
        elif kind == 'depot':
            _, _, _, size, turn = item
            lod_prop(name, lambda detail: op.depot(x, y, floor, size, turn, detail))
        elif kind == 'bunker':
            _, _, _, length, width, turn = item
            lod_prop(name, lambda detail: op.bunker(x, y, floor, length, width, turn, detail))
        elif kind == 'turret':
            lod_prop(name, lambda detail: op.turret(x, y, floor, (index * 47) % 360, detail))
        elif kind == 'tank':
            _, _, _, radius, height = item
            lod_prop(name, lambda detail: op.tank(x, y, floor, radius, height, detail))
        elif kind == 'container':
            _, _, _, turn, levels = item
            colors = ('container_red', 'container_blue', 'container_orange')
            mesh = props.Mesh()
            for level in range(levels):
                props._caster_pause[0] += 1
                piece = props.shipping_container((0, 0, floor + level * lay.CONTAINER[2]), lay.CONTAINER[0], lay.CONTAINER[1],
                                                 lay.CONTAINER[2] - 2, True, colors[(index + level) % 3], index * 7 + level)
                props._caster_pause[0] -= 1
                _rotate_into(mesh, piece, x, y, turn + (4 if level else 0))
            props.caster([(px, py, z) for px, py in lay.rotated_rect(x, y, lay.CONTAINER[0], lay.CONTAINER[1], turn)
                          for z in (floor, floor + lay.CONTAINER[2] * levels)])
            props.add_prop(name, mesh)
        elif kind == 'barricade':
            x1, y1 = item[3], item[4]
            lod_prop(name, lambda detail: op.barricade((x, y), (x1, y1), floor, detail))
        elif kind == 'mast':
            lod_prop(name, lambda detail: op.mast(x, y, floor, item[3], detail))
        elif kind == 'blastwall':
            x1, y1 = item[3], item[4]
            lod_prop(name, lambda detail: op.blastwall((x, y), (x1, y1), floor, detail))
    for shape, data, height, floor in lay.footprints():
        clip_footprint(shape, data, height, floor)


def _rotate_into(target, piece, x, y, turn_degrees):
    turn = math.radians(turn_degrees)
    rotation = np.array([[math.cos(turn), -math.sin(turn), 0], [math.sin(turn), math.cos(turn), 0], [0, 0, 1]])
    for material, (positions, normals, faces, _) in piece.parts.items():
        pieces = piece.uvs.get(material, [])
        start = 0
        for index, block in enumerate(positions):
            moved = block @ rotation.T + np.array([x, y, 0])
            uv = pieces[index] if index < len(pieces) else None
            target.add(material, moved, normals[index] @ rotation.T, faces[index] - start, uv)
            start += len(block)


# ================================================================ затенение палуб

AO_SIZE = 768
AO_RADIUS = 240
AO_RAYS = 40
AO_STRENGTH = 0.6


def deck_occlusion():
    """доля закрытого неба над палубой (по формам теней построек и стен палуб): карта для
    ступени шейдера палуб; 0..1 — множитель."""
    coords = -lay.PLAY + (np.arange(AO_SIZE) + 0.5) * 2 * lay.PLAY / AO_SIZE
    world_x, world_y = np.meshgrid(coords, -coords)
    if NAV:
        return np.ones(world_x.shape)
    import orbital_balance as balance
    floor = np.full(world_x.shape, float(lay.BASE_Z))
    for name in lay.DECKS:
        floor[balance.polygon_mask(lay.deck_polygon(name), world_x, world_y)] = lay.HIGH_Z
    from scipy.spatial import ConvexHull
    hulls = []
    for _, points in props.CASTERS:
        try:
            hull = ConvexHull(points)
        except Exception:
            continue
        vertices = points[hull.vertices]
        if len(vertices) > 110:
            vertices = vertices[np.linspace(0, len(vertices) - 1, 110).astype(int)]
            hull = ConvexHull(vertices)
        hulls.append((vertices.min(axis=0), vertices.max(axis=0), hull.equations))
    directions = isl._sky_directions(AO_RAYS)
    blocked = np.zeros(world_x.shape + (AO_RAYS,), dtype=bool)
    for mins, maxs, planes in hulls:
        near = (world_x > mins[0] - AO_RADIUS) & (world_x < maxs[0] + AO_RADIUS) & \
            (world_y > mins[1] - AO_RADIUS) & (world_y < maxs[1] + AO_RADIUS) & (floor + 2 < maxs[2])
        all_rows, all_cols = np.nonzero(near)
        normals, offsets = planes[:, :3], planes[:, 3]
        facing = directions @ normals.T
        entering = facing < -1e-9
        leaving = facing > 1e-9
        chunk = max(200, int(4e6 / (AO_RAYS * len(planes))))
        for first in range(0, len(all_rows), chunk):
            rows, cols = all_rows[first:first + chunk], all_cols[first:first + chunk]
            origins = np.stack([world_x[rows, cols], world_y[rows, cols], floor[rows, cols] + 2.0], axis=1)
            start = -(origins @ normals.T + offsets)
            with np.errstate(divide='ignore', invalid='ignore'):
                limit = start[:, None, :] / facing[None, :, :]
            t_enter = np.where(entering[None], limit, -np.inf).max(axis=2)
            t_exit = np.where(leaving[None], limit, np.inf).min(axis=2)
            parallel_out = ((~entering & ~leaving)[None] & (start[:, None, :] < 0)).any(axis=2)
            hit = (t_enter < t_exit) & (t_exit > 0.5) & (t_enter < AO_RADIUS) & ~parallel_out
            blocked[rows, cols] |= hit
    visible = 1 - blocked.mean(axis=2)
    factor = 1 - AO_STRENGTH * (1 - visible)
    from scipy.ndimage import gaussian_filter
    factor = gaussian_filter(factor, 1.0)
    print(f'deck occlusion: min {factor.min():.2f}')
    return np.clip(factor, 0.35, 1)


DECK_SHADER = """textures/walker/{name}
{{
	qer_editorimage textures/walker/{name}.tga
	q3map_lightmapsamplesize 8
	{{
		map $lightmap
		rgbGen identity
	}}
	{{
		map textures/walker/{name}.jpg
		blendFunc GL_DST_COLOR GL_ZERO
		rgbGen identity
	}}
	{{
		clampmap textures/walker/orbital_ao.jpg
		blendFunc GL_DST_COLOR GL_ZERO
		rgbGen identity
		tcGen vector ( {sx:.8f} 0 0 ) ( 0 {sy:.8f} 0 )
		tcMod transform 1 0 0 1 0.5 0.5
	}}
}}
"""


# ================================================================ текстуры и небо

def sun_vector():
    azimuth, elevation = math.radians(SUN[4]), math.radians(SUN[5])
    return np.array([math.cos(elevation) * math.cos(azimuth), math.cos(elevation) * math.sin(azimuth), math.sin(elevation)])


def make_textures():
    if NAV:
        return
    env = sp.tex_env([(sun_vector(), (1.0, 0.95, 0.88), 0.9, 0.2)])
    glint = sp.tex_env([(sun_vector(), (1.0, 0.92, 0.80), 1.0, 0.12)], dark=True)
    images = {
        DECK: op.tex_deck(11), DECK_HIGH: op.tex_deck(12, (104, 112, 126)), WALL: op.tex_bulkhead(21),
        HULL: op.tex_steel(22, (70, 74, 82)),
        op.STEEL: op.tex_steel(31, (92, 104, 122)), op.STEEL_DARK: op.tex_steel(32, (62, 66, 72)),
        op.HAZARD: isl_hazard(), op.RUST: op.tex_steel(33, (112, 96, 82)),
        op.WINDOW: op.tex_window(), op.SLIT: op.tex_slit(), op.GLOW_BLUE: op.tex_glow((130, 210, 255)),
        op.GLOW_RED: op.tex_glow((255, 70, 50)), 'or_env': env, 'or_glint': glint,
        'metal_panel': isl.tex_metal(61, (112, 122, 128), 64, 0.15), 'metal_rust': isl.tex_metal(62, (100, 92, 84), 32, 0.55),
        'hazard': isl.tex_hazard(71), 'lamp_glass': isl.tex_lamp_glass(), 'glow_red': isl.tex_glow((255, 70, 50)),
        'container_red': isl.tex_container(81, (138, 50, 36)), 'container_blue': isl.tex_container(82, (44, 70, 120)),
        'container_orange': isl.tex_container(83, (176, 104, 40)),
    }
    for name, image in images.items():
        isl.save_texture(f'textures/walker/{name}', image)
    for index, letter in enumerate('ABCDE'):
        isl.save_texture(f'textures/walker/or_beacon_{letter.lower()}', op.tex_pad(letter, isl.FONT_TITLE, 560 + index))
    isl.save_texture('textures/walker/macro', isl.tex_macro(131))


def isl_hazard():
    import make_inferno_textures as itex
    return itex.hazard(9, 512)


def sky_color(direction):
    """космос: чёрно-синий фон, звёзды, полоса Млечного пути, солнце; внизу планета
    (пустыня с облаками, голубая дымка атмосферы по краю), над горизонтом далёкая луна."""
    color = np.zeros(direction.shape)
    color[...] = (4, 6, 14)
    local = np.random.default_rng(81)
    # Млечный путь: полоса вокруг наклонной оси
    band_axis = np.array([0.3, 0.8, 0.52]); band_axis /= np.linalg.norm(band_axis)
    band = np.exp(-(direction @ band_axis) ** 2 / 0.035)
    clouds = np.zeros(direction.shape[:-1])
    for octave in range(6):
        frequency = 3.0 * 2 ** octave
        for _ in range(3):
            axis = local.normal(0, 1, 3); axis /= np.linalg.norm(axis)
            clouds += np.sin((direction @ axis) * frequency + local.random() * 6.28) / (1.8 ** octave)
    glow = band * np.clip(0.5 + 0.35 * clouds, 0, 1.2)
    color += glow[..., None] * np.array([60, 70, 110])
    dust = band * np.clip(clouds - 0.6, 0, 1)
    color *= (1 - 0.5 * dust)[..., None]
    nebula = np.clip(clouds - 0.9, 0, 1) * np.exp(-((direction @ np.array([-0.6, 0.2, 0.77])) - 1) ** 2 / 0.02)
    color += nebula[..., None] * np.array([140, 60, 110]) * 0.8
    # звёзды: случайные точки, яркость и размер разные, в полосе Млечного пути гуще
    from scipy.spatial import cKDTree
    star_random = np.random.default_rng(83)
    count = 9000
    stars = star_random.normal(0, 1, (count, 3))
    stars /= np.linalg.norm(stars, axis=1, keepdims=True)
    keep = star_random.random(count) < 0.45 + 0.55 * np.exp(-(stars @ band_axis) ** 2 / 0.05)
    stars = stars[keep]
    brightness = star_random.random(len(stars)) ** 3 * 230 + 25
    tint = np.where(star_random.random(len(stars))[:, None] < 0.2, np.array([1.0, 0.85, 0.7]), np.array([0.85, 0.92, 1.0]))
    flat = direction.reshape(-1, 3)
    distance, nearest = cKDTree(stars).query(flat, k=1)
    size = 0.0016 + 0.0016 * (brightness[nearest] / 255)
    spot = np.exp(-(distance / size) ** 2)
    color += (spot[:, None] * brightness[nearest][:, None] * tint[nearest]).reshape(color.shape)
    # солнце
    closeness = np.clip(direction @ sun_vector(), 0, 1)
    color += np.array([255, 240, 220]) * (closeness ** 40 * 0.35 + closeness ** 900 * 3.0)[..., None]
    # планета внизу
    center = np.array([0.25, -0.35, -0.9]); center /= np.linalg.norm(center)
    angle = np.arccos(np.clip(direction @ center, -1, 1))
    radius = 1.05
    disc = np.clip((radius - angle) / 0.01, 0, 1)
    # точка поверхности: луч до шара (центр на расстоянии 1, угловой радиус radius)
    sine = math.sin(radius)
    cosine = np.cos(np.minimum(angle, radius))
    reach = cosine - np.sqrt(np.clip(sine ** 2 - np.sin(np.minimum(angle, radius)) ** 2, 0, None))
    surface_normal = (reach[..., None] * direction - center) / sine
    def surface_noise(base, octaves, falloff):
        field = np.zeros(direction.shape[:-1])
        for octave in range(octaves):
            frequency = base * 2 ** octave
            for _ in range(3):
                axis = local.normal(0, 1, 3); axis /= np.linalg.norm(axis)
                field += np.sin((surface_normal @ axis) * frequency + local.random() * 6.28) / (falloff ** octave)
        return field / 3
    terrain = surface_noise(3.0, 7, 1.8)
    land = np.array([146, 106, 70]) + np.array([40, 30, 18]) * np.clip(terrain, -1, 1)[..., None]
    lowland = np.clip((-terrain - 0.25) * 3, 0, 1)
    land = land * (1 - lowland[..., None]) + np.array([92, 74, 60]) * lowland[..., None]
    cloud = np.clip((surface_noise(4.0, 7, 1.6) - 0.35) * 1.4, 0, 0.8)
    planet = land * (1 - cloud[..., None]) + np.array([226, 224, 220]) * cloud[..., None]
    light = np.clip(0.06 + 1.0 * (surface_normal @ sun_vector()), 0.05, 1.0)
    planet *= light[..., None]
    rim = np.clip(1 - np.abs(angle - radius) / 0.05, 0, 1) * np.clip(light * 1.3, 0.2, 1)
    color = color * (1 - disc[..., None]) + planet * disc[..., None] + rim[..., None] * np.array([110, 160, 255]) * 0.8
    # луна
    moon = np.array([-0.55, 0.6, 0.58]); moon /= np.linalg.norm(moon)
    moon_angle = np.arccos(np.clip(direction @ moon, -1, 1))
    moon_disc = np.clip((0.05 - moon_angle) / 0.003, 0, 1)
    moon_light = np.clip(0.2 + 0.8 * (direction @ sun_vector()), 0.1, 1)
    color = color * (1 - moon_disc[..., None]) + np.array([190, 186, 178]) * moon_light[..., None] * moon_disc[..., None]
    return np.clip(color, 0, 255)


def make_sky():
    if NAV:
        return
    size = 512
    axis_map = [(3, -1, 2), (-3, 1, 2), (1, 3, 2), (-1, -3, 2), (-2, -1, 3), (2, -1, -3)]
    texorder = [0, 2, 1, 3, 4, 5]
    suffix = ['rt', 'bk', 'lf', 'ft', 'up', 'dn']
    v_index, u_index = np.mgrid[0:size, 0:size] + 0.5
    s_coord = u_index / size * 2 - 1
    t_coord = 1 - v_index / size * 2
    base = np.stack([s_coord, t_coord, np.ones_like(s_coord)], axis=-1)
    for axis, mapping in enumerate(axis_map):
        direction = np.zeros_like(base)
        for component, source in enumerate(mapping):
            value = base[..., abs(source) - 1]
            direction[..., component] = value if source > 0 else -value
        direction /= np.linalg.norm(direction, axis=-1, keepdims=True)
        isl.save_texture(f'env/orbital_sky_{suffix[texorder[axis]]}', Image.fromarray(sky_color(direction).astype(np.uint8)))


def add_hull():
    """оболочка неба со всех сторон, в том числе снизу (под станцией космос)."""
    margin = 16
    half = lay.HALF
    low, high = -1600, 1800
    sky = isl.SKY_SHADER
    for bx0, by0, bz0, bx1, by1, bz1 in [
            (-half - margin, -half - margin, low - margin, half + margin, half + margin, low),
            (-half - margin, -half - margin, high, half + margin, half + margin, high + margin),
            (-half - margin, -half - margin, low, -half, half + margin, high),
            (half, -half - margin, low, half + margin, half + margin, high),
            (-half, -half - margin, low, half, -half, high),
            (-half, half, low, half, half + margin, high)]:
        isl.add_box(bx0, by0, bz0, bx1, by1, bz1, sky, sky, sky, detail=False)


# ================================================================ шейдеры

def extra_shaders():
    r, g, b, intensity, azimuth, elevation = SUN
    return f"""textures/walker/orbital_sky
{{
	qer_editorimage env/orbital_sky_up.tga
	surfaceparm sky
	surfaceparm noimpact
	surfaceparm nolightmap
	surfaceparm nomarks
	q3map_sun {r} {g} {b} {intensity} {azimuth} {elevation}
	q3map_surfacelight 0
	skyparms env/orbital_sky - -
}}
"""


def sheen(text):
    """отблеск крашеной стали: карта окружения (tcGen environmentUp), как у «Шпилей»."""
    blocks = text.split('\ntextures/')
    out = []
    for block in blocks:
        head = block.split('\n', 1)[0].strip()
        for material, strength in SHEEN.items():
            if head.startswith(f'walker/v_{material}_lod') or head == f'walker/v_{material}':
                stage = (f"\t{{\n\t\tclampmap textures/walker/or_env.jpg\n\t\tblendFunc GL_DST_COLOR GL_ONE\n"
                         f"\t\ttcGen environmentUp\n\t\trgbGen const ( {strength} {strength} {strength} )\n\t}}\n"
                         f"\t{{\n\t\tclampmap textures/walker/or_glint.jpg\n\t\tblendFunc GL_SRC_ALPHA GL_ONE\n"
                         f"\t\ttcGen environmentUp\n\t\trgbGen exactVertex\n\t\talphaGen const {GLINT[material]}\n\t}}\n")
                marker = '\t\trgbGen exactVertex\n\t}\n'
                if marker in block:
                    block = block.replace(marker, marker + stage, 1)
                break
        out.append(block)
    return '\ntextures/'.join(out)


def emissive(text):
    """окна, бойницы, огни: без освещения (полная яркость), без игровых теней."""
    blocks = text.split('\ntextures/')
    out = []
    for block in blocks:
        head = block.split('\n', 1)[0].strip()
        if re.match(r'walker/v_(or_window|or_slit|or_glow_blue|or_glow_red)(_lod|$)', head):
            block = block.replace('rgbGen exactVertex', 'rgbGen identity')
            block = block.replace('{\n', '{\n\tsurfaceparm nolightmap\n\treceiveNoShadows\n', 1)
        out.append(block)
    return '\ntextures/'.join(out)


# ================================================================ вывод

def write_map(pads):
    worldspawn = {'classname': 'worldspawn', 'message': mb.TITLE, 'ambient': str(mb.AMBIENT), '_color': WORLD_COLOR,
                  'gridsize': '128 128 128', '_blocksize': '0 0 0', 'barrier': '0', 'sunshadow': f'{mb.SUN_SHADOW:g}'}
    entities = []
    for letter, (x, y, z) in pads.items():
        entities.append({'classname': 'team_beacon', 'origin': f'{x} {y} {int(z)}', 'radius': str(lay.BEACON_RADIUS),
                         'letter': letter.upper()})
    for letter, (x, y, z) in pads.items():
        entities.append({'classname': 'target_location', 'origin': f'{x} {y} {int(z) + 40}', 'message': f'Beacon {letter.upper()}'})
    for team, angle in (('blue', 270), ('red', 90)):
        for x, y in lay.SPAWNS[team]:
            z = int(lay.floor_at(x, y)) + 40
            for classname in (f'team_CTF_{team}spawn', f'team_CTF_{team}player', 'info_player_deathmatch'):
                entities.append({'classname': classname, 'origin': f'{x} {y} {z}', 'angle': str(angle)})
    entities.append({'classname': 'info_player_intermission', 'origin': mb.INTERMISSION[0], 'angles': mb.INTERMISSION[1]})
    for x, y in ((0, 0), (-1000, 1300), (1000, -1300)):
        entities.append({'classname': 'target_speaker', 'origin': f'{x} {y} 200', 'noise': 'sound/world/wind_loop.wav', 'spawnflags': '1'})
    prop_entities, _ = props.write_props(isl.COMPILE)
    entities += prop_entities
    for x, y, z, intensity, color in LIGHTS + op.LIGHTS:
        entities.append({'classname': 'light', 'origin': f'{round(x)} {round(y)} {round(z)}', 'light': str(intensity),
                         '_color': f'{color[0]:.2f} {color[1]:.2f} {color[2]:.2f}'})
    lines = [f'// WALKER map {mb.MAP}, generated by walker/tools/' + os.path.basename(sys.argv[0]), '{']
    lines += [f'"{key}" "{value}"' for key, value in worldspawn.items()]
    for brush, inside in isl.BRUSHES:
        lines.append(brush.text(inside))
    lines.append('}')
    for entity in entities:
        lines.append('{')
        lines += [f'"{key}" "{value}"' for key, value in entity.items()]
        lines.append('}')
    path = os.path.join(isl.COMPILE, 'maps', mb.MAP + '.map')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='ascii', newline='\n') as file:
        file.write('\n'.join(lines) + '\n')
    print('brushes:', len(isl.BRUSHES), 'lights:', len(LIGHTS) + len(op.LIGHTS), '->', path)


def levelshot():
    import orbital_balance as balance
    grid_x, grid_y, level, kind, blocked, sight = balance.build()
    rgb = np.zeros(level.shape + (3,))
    rgb[...] = (8, 10, 22)
    rgb[kind == 0] = (112, 118, 128)
    rgb[kind == 1] = (150, 160, 176)
    rgb[kind == 2] = (132, 140, 152)
    rgb[(sight - level > 20) & (kind >= 0)] = (210, 170, 60)
    image = Image.fromarray(rgb[::-1].astype(np.uint8)).resize((512, 512), Image.LANCZOS)
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(isl.FONT_TITLE, 26)
    for letter, (x, y) in lay.BEACONS.items():
        px, py = (x + lay.PLAY) / (2 * lay.PLAY) * 512, (lay.PLAY - y) / (2 * lay.PLAY) * 512
        radius = lay.BEACON_RADIUS / (2 * lay.PLAY) * 512
        draw.ellipse([px - radius, py - radius, px + radius, py + radius], outline=(90, 220, 255), width=3)
        draw.text((px, py), letter.upper(), font=font, fill=(255, 255, 255), anchor='mm')
    path = os.path.join(isl.DATA, 'levelshots', mb.MAP + '.jpg')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.convert('RGB').save(path, quality=90)


def main():
    make_textures()
    make_sky()
    add_hull()
    deck(lay.PLATFORM, lay.BASE_Z - 64, lay.BASE_Z, DECK, HULL)
    for name in lay.DECKS:
        deck(lay.deck_polygon(name), lay.BASE_Z - 8, lay.HIGH_Z, DECK_HIGH, WALL)
    ramps()
    pads = {letter: (x, y, beacon_pad(letter, x, y)) for letter, (x, y) in lay.BEACONS.items()}
    buildings()
    outer_edge()
    deck_kerbs()
    keel()
    if not NAV:
        occlusion = deck_occlusion()
        isl.save_texture('textures/walker/orbital_ao', Image.fromarray(np.round(occlusion * 255).astype(np.uint8)), quality=92)
    text = isl.SHADERS.replace('// WALKER map shaders: wk_islands', '// WALKER map shaders: ' + mb.MAP)
    for name in (DECK, DECK_HIGH):
        text += DECK_SHADER.format(name=name, sx=1.0 / (2 * lay.PLAY), sy=-1.0 / (2 * lay.PLAY))
    text += isl.lightmapped_shaders() + sheen(emissive(isl.vertex_lit_shaders())) + extra_shaders()
    text = isl.mark_no_sun_shadow(text)
    mb.write_shaders(text)
    write_map(pads)
    if not NAV:
        levelshot()


if __name__ == '__main__':
    main()
