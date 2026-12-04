#!/usr/bin/env python3
"""
Программные модели WALKER: роботы STRIZH (лёгкий разведчик) и MOLOT (тяжёлый штурмовик),
шесть видов оружия для слотов роботов.

python3 walker/tools/make_robots.py <папка базовых данных>

Роботы: в <папке>/models/players/<робот>/ пишутся lower.glb, upper.glb, head.glb (жёсткие
узлы с анимацией; движок переводит их в MD3, renderer/tr_model_glb.c), animation.cfg (кадры
как у K7), текстуры материалов окраски default (окраску color делает bake_walker.py), файлы .skin и значки. Единицы как у
K7 (1 единица glTF = 14 единиц Quake, asset.extras.q3_scale 14), поэтому потом их можно
запечь тем же bake_walker.py (тени в углах, потёртости, грязь) и упростить make_lods.py.

Слоты оружия: теги tag_weapon1.. в upper.glb (у STRIZH: 1 — средний справа, 2 — лёгкий
слева; у MOLOT: 1 — тяжёлый на правом плече). Оружие: models/robotweapons/<id>.glb, начало
координат — точка крепления, ствол по +X, тег tag_flash — дульный срез; шейдеры материалов
оружия и роботов в scripts/walker_robots.shader.

Модель строится в координатах Quake (X вперёд, Y влево, Z вверх, начало — точка игрока,
земля на Z = -24) и переводится в glTF (+X влево, +Y вверх, +Z вперёд) при записи.

Ноги — две кости с обратной кинематикой: ступня в опоре идёт назад ровно с той скоростью,
с какой движется робот (темп ног в cgame = скорость / cg_strideSpeed 110), в переносе —
поднимается и выносится вперёд.
"""
import json, math, os, struct, sys, zlib
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.spatial import ConvexHull, HalfspaceIntersection
import rod_shader
import lamp_textures       # 30.11.2026: рисунок стёкол фар

OUT = sys.argv[1] if __name__ == '__main__' else None   # при импорте задаёт вызывающий
GROUND = -24.0
STRIDE_SPEED = 110.0          # cg_strideSpeed: при этой скорости анимация идёт в своём темпе
SCHEMES = ('default',)       # 01.12.2026: окраски команд убраны, цвет выбирает игрок (bake_walker.py, color)
ROBOT_SCALE = 14.0            # единиц Quake в единице glTF у роботов (как у K7)

DEATHS = [('BOTH_DEATH1', 15), ('BOTH_DEAD1', 1), ('BOTH_DEATH2', 15), ('BOTH_DEAD2', 1),
          ('BOTH_DEATH3', 15), ('BOTH_DEAD3', 1)]
TORSO = [('TORSO_GESTURE', 20), ('TORSO_ATTACK', 6), ('TORSO_ATTACK2', 6), ('TORSO_DROP', 5),
         ('TORSO_RAISE', 5), ('TORSO_STAND', 15), ('TORSO_STAND2', 1)]
LEGS = [('LEGS_WALKCR', 15, 16), ('LEGS_WALK', 15, 18), ('LEGS_RUN', 10, 18), ('LEGS_BACK', 15, 18),
        ('LEGS_SWIM', 15, 15), ('LEGS_JUMP', 8, 15), ('LEGS_LAND', 6, 15), ('LEGS_JUMPB', 8, 15),
        ('LEGS_LANDB', 6, 15), ('LEGS_IDLE', 15, 15), ('LEGS_IDLECR', 15, 15), ('LEGS_TURN', 8, 15)]
GLB_FPS = 15


# ================================================================ геометрия

class Part:
    """сетка одного узла: треугольники по материалам, в координатах узла (Quake)."""
    def __init__(self):
        self.groups = {}
        self.decals = []        # надписи и знаки для запекания оружия (bake_weapons.py), координаты Quake

    def add(self, material, positions, normals, uvs, faces):
        group = self.groups.setdefault(material, ([], [], [], []))
        base = sum(len(chunk) for chunk in group[0])
        group[0].append(np.asarray(positions, dtype=np.float32))
        group[1].append(np.asarray(normals, dtype=np.float32))
        group[2].append(np.asarray(uvs, dtype=np.float32))
        group[3].append(np.asarray(faces, dtype=np.int64) + base)

    def arrays(self, material):
        positions, normals, uvs, faces = self.groups[material]
        return (np.concatenate(positions), np.concatenate(normals), np.concatenate(uvs), np.concatenate(faces))

    def triangles(self):
        return sum(len(self.arrays(material)[3]) for material in self.groups)

    def merge(self, other):
        """добавить треугольники другой сетки (в тех же координатах)."""
        for material in other.groups:
            positions, normals, uvs, faces = other.arrays(material)
            self.add(material, positions, normals, uvs, faces)


def planar_uv(points, normal, scale=1 / 32.0):
    axis = int(np.argmax(np.abs(normal)))
    keep = [index for index in range(3) if index != axis]
    return np.asarray(points)[:, keep] * scale


# скругление рёбер выпуклых тел (29.11.2026, STRIZH): material -> доля наименьшего размера
# тела (радиус не больше ROUND_MAX); пусто - рёбра острые. Ставит строитель робота на время
# своей сборки (strizh()).
ROUND_MATERIALS = {}
ROUND_MAX = 0.75
ROUND_MIN_SIZE = 1.2          # тела тоньше - без скругления (болты, пластины, кромки)

# направления, которыми скругляется ребро: оси, диагонали граней и углов куба
_ROUND_DIRECTIONS = np.array([d for d in
                              [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
                              if any(d)], dtype=float)
_ROUND_DIRECTIONS /= np.linalg.norm(_ROUND_DIRECTIONS, axis=1, keepdims=True)


def rounded_points(points, radius):
    """точки тела со скруглёнными рёбрами и их нормали: тело сжимается на radius (плоскости
    граней внутрь), затем к каждой вершине прибавляется radius по 26 направлениям - грани
    остаются на месте, рёбра и углы становятся фасками в два-три ряда. None - не вышло."""
    shape = ConvexHull(points)
    centre = points.mean(axis=0)
    halfspaces = shape.equations.copy()
    halfspaces[:, 3] += radius
    if np.any(halfspaces[:, :3] @ centre + halfspaces[:, 3] >= -1e-6):
        return None
    try:
        inner = HalfspaceIntersection(halfspaces, centre).intersections
    except Exception:
        return None
    inner = np.unique(np.round(inner, 6), axis=0)
    result = (inner[:, None, :] + radius * _ROUND_DIRECTIONS[None, :, :]).reshape(-1, 3)
    directions = np.tile(_ROUND_DIRECTIONS, (len(inner), 1))
    return result, directions


def hull(part, material, points):
    """выпуклое тело по точкам, грани плоские; материалы ROUND_MATERIALS - со скруглёнными
    рёбрами: на фаске нормали вершин - направления скругления (плавный переход блика с
    грани на грань), на больших гранях - нормаль грани."""
    points = np.asarray(points, dtype=float)
    share = ROUND_MATERIALS.get(material)
    if share:
        extent = np.ptp(points, axis=0)
        smallest = float(np.min(extent))
        if smallest >= ROUND_MIN_SIZE:
            rounded = rounded_points(points, min(ROUND_MAX, share * smallest))
            if rounded is not None:
                rounded_hull(part, material, *rounded)
                return
    shape = ConvexHull(points)
    for simplex, equation in zip(shape.simplices, shape.equations):
        triangle = points[simplex]
        normal = equation[:3]
        if np.dot(np.cross(triangle[1] - triangle[0], triangle[2] - triangle[0]), normal) < 0:
            triangle = triangle[[0, 2, 1]]
        part.add(material, triangle, [normal] * 3, planar_uv(triangle, normal), [(0, 1, 2)])


def rounded_hull(part, material, points, directions):
    shape = ConvexHull(points)
    for simplex, equation in zip(shape.simplices, shape.equations):
        triangle = points[simplex]
        normal = equation[:3]
        vertex_normals = directions[simplex]
        # большая грань: у всех вершин одно направление - нормаль грани; фаска - направления
        if np.allclose(vertex_normals[0], vertex_normals[1]) and np.allclose(vertex_normals[0], vertex_normals[2]):
            vertex_normals = np.array([normal] * 3)
        if np.dot(np.cross(triangle[1] - triangle[0], triangle[2] - triangle[0]), normal) < 0:
            triangle = triangle[[0, 2, 1]]
            vertex_normals = vertex_normals[[0, 2, 1]]
        part.add(material, triangle, vertex_normals, planar_uv(triangle, normal), [(0, 1, 2)])


def bevel_points(center, size, bevel=0.0, taper=(1.0, 1.0), shift=(0.0, 0.0)):
    """точки бруса с фаской: верх сужен в taper раз и сдвинут на shift."""
    cx, cy, cz = center
    hx, hy, hz = size[0] / 2, size[1] / 2, size[2] / 2
    points = []
    for sz in (-1, 1):
        scale_x = 1.0 if sz < 0 else taper[0]
        scale_y = 1.0 if sz < 0 else taper[1]
        ox = 0.0 if sz < 0 else shift[0]
        oy = 0.0 if sz < 0 else shift[1]
        for sx in (-1, 1):
            for sy in (-1, 1):
                x = cx + ox + sx * hx * scale_x
                y = cy + oy + sy * hy * scale_y
                z = cz + sz * hz
                if bevel <= 0:
                    points.append((x, y, z))
                    continue
                # угол заменяют три точки: фаска по каждому ребру
                points.append((x - sx * bevel, y, z))
                points.append((x, y - sy * bevel, z))
                points.append((x, y, z - sz * bevel))
    return points


def box(part, material, center, size, bevel=0.0, taper=(1.0, 1.0), shift=(0.0, 0.0)):
    hull(part, material, bevel_points(center, size, min(bevel, min(size) * 0.45), taper, shift))


def cylinder(part, material, start, end, radius, sides=10, radius_end=None, caps=True):
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    radius_end = radius if radius_end is None else radius_end
    axis = end - start
    length = np.linalg.norm(axis)
    axis /= length
    helper = np.array([0, 0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0, 0])
    side_u = np.cross(axis, helper); side_u /= np.linalg.norm(side_u)
    side_v = np.cross(axis, side_u)
    positions, normals, uvs, faces = [], [], [], []
    for index in range(sides + 1):
        angle = 2 * math.pi * index / sides
        direction = side_u * math.cos(angle) + side_v * math.sin(angle)
        normal = direction + axis * (radius - radius_end) / length
        normal /= np.linalg.norm(normal)
        positions += [start + direction * radius, end + direction * radius_end]
        normals += [normal, normal]
        uvs += [(index / sides, 0), (index / sides, length / 32.0)]
    for index in range(sides):
        a, b, c, d = 2 * index, 2 * index + 1, 2 * index + 3, 2 * index + 2
        faces += [(a, d, c), (a, c, b)]
    points = np.asarray(positions)
    normal = np.cross(points[faces[0][1]] - points[faces[0][0]], points[faces[0][2]] - points[faces[0][0]])
    if np.dot(normal, normals[faces[0][0]]) < 0:
        faces = [(face[0], face[2], face[1]) for face in faces]
    part.add(material, positions, normals, uvs, faces)
    if caps:
        for center, cap_radius, sign in ((start, radius, -1), (end, radius_end, 1)):
            ring = [center + (side_u * math.cos(2 * math.pi * k / sides) + side_v * math.sin(2 * math.pi * k / sides)) * cap_radius
                    for k in range(sides)]
            cap_normal = axis * sign
            cap_faces = [(0, k, k + 1) for k in range(1, sides - 1)]
            ring_points = np.asarray(ring)
            normal = np.cross(ring_points[1] - ring_points[0], ring_points[2] - ring_points[0])
            if np.dot(normal, cap_normal) < 0:
                cap_faces = [(face[0], face[2], face[1]) for face in cap_faces]
            part.add(material, ring, [cap_normal] * sides, planar_uv(ring, cap_normal), cap_faces)


def side(points, sign):
    """точки, заданные для правой стороны (y < 0); sign 1 — отражение налево."""
    return [(x, -y, z) for x, y, z in points] if sign > 0 else list(points)


# ================================================================ узлы и анимация

def quat_axis(axis, angle):
    axis = np.asarray(axis, dtype=float); axis /= np.linalg.norm(axis)
    half = angle / 2
    return np.array([math.cos(half), *(axis * math.sin(half))])      # w, x, y, z


def quat_mul(a, b):
    w1, x1, y1, z1 = a; w2, x2, y2, z2 = b
    return np.array([w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                     w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2])


IDENTITY = np.array([1.0, 0, 0, 0])


def quat_rotate(quat, vector):
    """вектор, повёрнутый кватернионом (w, x, y, z)."""
    axis = np.asarray(quat[1:], dtype=float)
    vector = np.asarray(vector, dtype=float)
    return vector + 2 * np.cross(axis, np.cross(axis, vector) + quat[0] * vector)


def quat_conjugate(quat):
    return np.array([quat[0], -quat[1], -quat[2], -quat[3]])


def pitch(angle):          # вокруг Y (влево): положительный угол — нос вниз
    return quat_axis((0, 1, 0), angle)


def roll(angle):
    return quat_axis((1, 0, 0), angle)


def yaw(angle):
    return quat_axis((0, 0, 1), angle)


class Node:
    def __init__(self, name, translation=(0, 0, 0), part=None, parent=None):
        self.name = name
        self.translation = np.asarray(translation, dtype=float)
        self.rotation = IDENTITY.copy()
        self.part = part
        self.children = []
        if parent:
            parent.children.append(self)
        self.keys = {}        # анимация -> список (translation, rotation)


def collect(root):
    nodes = []
    def walk(node):
        nodes.append(node)
        for child in node.children:
            walk(child)
    walk(root)
    return nodes


# ================================================================ glTF

def q2g(vector, scale=1.0):
    return [float(vector[1]) / scale, float(vector[2]) / scale, float(vector[0]) / scale]


def q2g_quat(quat):
    w, x, y, z = quat
    return [float(y), float(z), float(x), float(w)]


class GlbWriter:
    def __init__(self):
        self.binary = bytearray()
        self.views, self.accessors = [], []

    def blob(self, data, target=None):
        while len(self.binary) % 4:
            self.binary.append(0)
        view = {'buffer': 0, 'byteOffset': len(self.binary), 'byteLength': len(data)}
        if target:
            view['target'] = target
        self.binary += data
        self.views.append(view)
        return len(self.views) - 1

    def accessor(self, array, kind, component, target=None, bounds=False):
        array = np.ascontiguousarray(array)
        view = self.blob(array.tobytes(), target)
        accessor = {'bufferView': view, 'componentType': component, 'count': int(array.shape[0]), 'type': kind}
        if bounds:
            flat = array.reshape(array.shape[0], -1)
            accessor['min'] = [float(v) for v in flat.min(axis=0)]
            accessor['max'] = [float(v) for v in flat.max(axis=0)]
        self.accessors.append(accessor)
        return len(self.accessors) - 1


def write_glb(path, root, animations, scale=1.0, shader_dir=None):
    """root — узел-корень; animations — [(имя, число кадров)] в порядке кадров; координаты делятся на scale.
    shader_dir: имя шейдера материала = <shader_dir>/<материал> (для моделей без .skin)."""
    writer = GlbWriter()
    nodes = collect(root)
    index_of = {id(node): position for position, node in enumerate(nodes)}
    materials = {}
    meshes = []
    gltf_nodes = []
    for node in nodes:
        entry = {'name': node.name, 'translation': q2g(node.translation, scale), 'rotation': q2g_quat(node.rotation)}
        if node.children:
            entry['children'] = [index_of[id(child)] for child in node.children]
        if node.part and node.part.groups:
            primitives = []
            for material in node.part.groups:
                positions, normals, uvs, faces = node.part.arrays(material)
                gpos = (positions[:, [1, 2, 0]] / scale).astype(np.float32)
                gnor = normals[:, [1, 2, 0]].astype(np.float32)
                if material not in materials:
                    materials[material] = len(materials)
                index_type = np.uint16 if len(positions) < 65535 else np.uint32
                primitives.append({
                    'attributes': {
                        'POSITION': writer.accessor(gpos, 'VEC3', 5126, 34962, bounds=True),
                        'NORMAL': writer.accessor(gnor, 'VEC3', 5126, 34962),
                        'TEXCOORD_0': writer.accessor(uvs.astype(np.float32), 'VEC2', 5126, 34962)},
                    'indices': writer.accessor(faces.reshape(-1).astype(index_type), 'SCALAR',
                                               5123 if index_type == np.uint16 else 5125, 34963),
                    'material': materials[material]})
            meshes.append({'name': node.name, 'primitives': primitives})
            entry['mesh'] = len(meshes) - 1
        gltf_nodes.append(entry)

    gltf_animations = []
    start = 0.0
    for name, frames in animations:
        times = np.array([start + frame / GLB_FPS for frame in range(frames)], dtype=np.float32)
        channels, samplers = [], []
        time_accessor = writer.accessor(times, 'SCALAR', 5126, bounds=True)
        for node in nodes:
            keys = node.keys.get(name)
            if not keys:
                continue
            translations = np.array([q2g(key[0], scale) for key in keys], dtype=np.float32)
            rotations = np.array([q2g_quat(key[1]) for key in keys], dtype=np.float32)
            samplers.append({'input': time_accessor, 'output': writer.accessor(translations, 'VEC3', 5126), 'interpolation': 'LINEAR'})
            channels.append({'sampler': len(samplers) - 1, 'target': {'node': index_of[id(node)], 'path': 'translation'}})
            samplers.append({'input': time_accessor, 'output': writer.accessor(rotations, 'VEC4', 5126), 'interpolation': 'LINEAR'})
            channels.append({'sampler': len(samplers) - 1, 'target': {'node': index_of[id(node)], 'path': 'rotation'}})
        gltf_animations.append({'name': name, 'extras': {'fps': GLB_FPS}, 'channels': channels, 'samplers': samplers})
        start += frames / GLB_FPS + 1.0

    material_list = []
    for name, _ in sorted(materials.items(), key=lambda item: item[1]):
        entry = {'name': name}
        if shader_dir:
            entry['extras'] = {'q3_shader': f'{shader_dir}/{name}'}
        material_list.append(entry)
    document = {
        'asset': {'version': '2.0', 'generator': 'WALKER make_robots.py', 'extras': {'q3_scale': scale}},
        'scene': 0, 'scenes': [{'nodes': [0]}],
        'nodes': gltf_nodes, 'meshes': meshes, 'materials': material_list,
        'accessors': writer.accessors, 'bufferViews': writer.views,
        'buffers': [{'byteLength': len(writer.binary)}],
    }
    if gltf_animations:
        document['animations'] = gltf_animations
    text = json.dumps(document, separators=(',', ':')).encode()
    text += b' ' * ((4 - len(text) % 4) % 4)
    while len(writer.binary) % 4:
        writer.binary.append(0)
    total = 12 + 8 + len(text) + 8 + len(writer.binary)
    with open(path, 'wb') as handle:
        handle.write(struct.pack('<III', 0x46546C67, 2, total))
        handle.write(struct.pack('<II', len(text), 0x4E4F534A)); handle.write(text)
        handle.write(struct.pack('<II', len(writer.binary), 0x004E4942)); handle.write(bytes(writer.binary))
    return sorted(materials, key=lambda name: materials[name])


# ================================================================ ноги

def leg_angles(hip, ankle, thigh, shin, knee_forward):
    """углы бедра и голени (вокруг Y) от вертикали вниз; 2 кости в плоскости XZ."""
    dx, dz = ankle[0] - hip[0], ankle[2] - hip[2]
    distance = min(math.hypot(dx, dz), thigh + shin - 0.01)
    base = math.atan2(-dx, -dz)
    cos_inner = (thigh ** 2 + distance ** 2 - shin ** 2) / (2 * thigh * distance)
    inner = math.acos(max(-1.0, min(1.0, cos_inner)))
    cos_knee = (thigh ** 2 + shin ** 2 - distance ** 2) / (2 * thigh * shin)
    knee = math.pi - math.acos(max(-1.0, min(1.0, cos_knee)))
    if knee_forward:
        return base - inner, base - inner + knee
    return base + inner, base + inner - knee


class Legs:
    def __init__(self, spec):
        self.spec = spec
        self.root = Node('lower_root')
        self.pelvis = Node('pelvis', (0, 0, spec['hip_z']), spec['pelvis_part'], self.root)
        self.tag_torso = Node('tag_torso', (0, 0, spec['torso_z']), None, self.pelvis)
        self.legs = []
        self.actuators = []
        for name, sign in (('l', 1), ('r', -1)):
            hip = Node(f'hip_{name}', (0, sign * spec['hip_y'], 0), spec['thigh_part'](sign), self.pelvis)
            knee = Node(f'knee_{name}', (0, 0, -spec['thigh']), spec['shin_part'](sign), hip)
            ankle = Node(f'ankle_{name}', (0, 0, -spec['shin']), spec['foot_part'](sign), knee)
            # мелкие детали ног (STRIZH, 29.11.2026): узлы detail_*, неподвижные внутри сустава
            for joint, key in ((hip, 'thigh_detail'), (knee, 'shin_detail'), (ankle, 'foot_detail')):
                if spec.get(key):
                    Node(f'detail_{key.split("_")[0]}_{name}', (0, 0, 0), spec[key](sign), joint)
            # гидроцилиндр голеностопа (STRIZH, 29.11.2026): корпус - узел голени на пальце,
            # шток - узел стопы на проушине пятки; в каждом кадре оба смотрят друг на друга
            # joint_actuators (MOLOT): цилиндры колена (корпус на бедре, шток на голени) и
            # голеностопа; stroke - размах расстояния палец - проушина, для проверки
            actuators = [dict(actuator, joint='ankle', stroke=spec.get('actuator_stroke'))
                         for actuator in spec.get('ankle_actuators', ())] + list(spec.get('joint_actuators', ()))
            for index, actuator in enumerate(actuators):
                parent, child = (hip, knee) if actuator['joint'] == 'knee' else (knee, ankle)
                barrel = Node(f'actuator_barrel_{name}{index}', actuator['pin'], actuator['barrel'], parent)
                rod = Node(f'actuator_rod_{name}{index}', actuator['eye'], actuator['rod'], child)
                self.actuators.append((child, barrel, rod, actuator.get('stroke')))
            self.legs.append((hip, knee, ankle, sign))

    def pose(self, pelvis_offset, pelvis_rotation, feet, foot_pitch=(0.0, 0.0)):
        spec = self.spec
        keys = {id(self.pelvis): (np.array([pelvis_offset[0], pelvis_offset[1], spec['hip_z'] + pelvis_offset[2]]), pelvis_rotation)}
        for (hip, knee, ankle, sign), (foot_x, foot_z), toe in zip(self.legs, feet, foot_pitch):
            hip_point = (pelvis_offset[0], 0, spec['hip_z'] + pelvis_offset[2])
            thigh_angle, shin_angle = leg_angles(hip_point, (foot_x, 0, foot_z), spec['thigh'], spec['shin'], spec['knee_forward'])
            keys[id(hip)] = (hip.translation, pitch(thigh_angle))
            keys[id(knee)] = (knee.translation, pitch(shin_angle - thigh_angle))
            keys[id(ankle)] = (ankle.translation, pitch(-shin_angle + toe))
        for child, barrel, rod, _ in self.actuators:
            keys[id(barrel)], keys[id(rod)] = actuator_keys(child.translation, keys[id(child)][1], barrel.translation, rod.translation)
        return keys

    def record(self, name, poses):
        nodes = collect(self.root)
        for node in nodes:
            node.keys[name] = []
        for keys in poses:
            for node in nodes:
                node.keys[name].append(keys.get(id(node), (node.translation, node.rotation)))


def actuator_keys(ankle_offset, ankle_rotation, pin, eye):
    """повороты корпуса (ось -Z от пальца) и штока (ось +Z от проушины) гидроцилиндра между
    голенью и стопой: корпус смотрит на проушину, шток - на палец (оба в плоскости XZ)."""
    eye_in_shin = ankle_offset + quat_rotate(ankle_rotation, eye)
    toward_eye = eye_in_shin - pin
    barrel = pitch(math.atan2(-toward_eye[0], -toward_eye[2]))
    pin_in_foot = quat_rotate(quat_conjugate(ankle_rotation), pin - ankle_offset)
    toward_pin = pin_in_foot - eye
    rod = pitch(math.atan2(toward_pin[0], toward_pin[2]))
    return (pin, barrel), (eye, rod)


def actuator_parts(pin, eye, ankle_offset, angles=(-1.1, 1.1), distances=None, thickness=1.0):
    """корпус и шток гидроцилиндра по размаху расстояния палец - проушина при поворотах стопы
    в пределах angles (радианы): корпус не доходит до проушины при самом коротком, шток не
    выходит из корпуса при самом длинном и не высовывается за палец."""
    pin, eye, ankle_offset = (np.asarray(value, dtype=float) for value in (pin, eye, ankle_offset))
    if distances is None:
        distances = [np.linalg.norm(ankle_offset + quat_rotate(pitch(angle), eye) - pin)
                     for angle in np.linspace(angles[0], angles[1], 45)]
    shortest, longest = min(distances), max(distances)      # distances - замер или выборка
    barrel_end = min(shortest - 1.2, max(longest - shortest + 1.4, 0.6 * shortest))
    rod_length = min(shortest - 0.6, longest - barrel_end + 1.0)
    # парой бок о бок, как на образцах механизмов с обратным коленом: корпус с оранжевым
    # воротником у пальца, шток с воротником у проушины
    barrel = Part()
    cylinder(barrel, 'dark', (0, -0.42 * thickness, 0), (0, 0.42 * thickness, 0), 0.42 * thickness, 12)                   # втулка пальца
    cylinder(barrel, 'accent', (0, 0, -0.3), (0, 0, -1.1), 0.52 * thickness, 16)                 # воротник
    cylinder(barrel, 'metal', (0, 0, -1.1), (0, 0, -barrel_end + 0.35), 0.58 * thickness, 16)    # корпус
    cylinder(barrel, 'dark', (0, 0, -barrel_end + 0.35), (0, 0, -barrel_end), 0.66 * thickness, 16)   # гайка сальника
    for z_value in (-1.5, -barrel_end + 0.7):
        cylinder(barrel, 'dark', (0, 0, z_value), (0, 0, z_value - 0.16), 0.64 * thickness, 16)      # пояса
    rod = Part()
    cylinder(rod, 'dark', (0, -0.4 * thickness, 0), (0, 0.4 * thickness, 0), 0.38 * thickness, 12)                      # проушина
    cylinder(rod, 'accent', (0, 0, 0.25), (0, 0, 0.85), 0.36 * thickness, 12)
    cylinder(rod, 'chrome', (0, 0, 0.85), (0, 0, rod_length), 0.26 * thickness, rod_shader.ROD_MIN_SIDES)
    return barrel, rod, (shortest, longest, barrel_end, rod_length)


def gait(phase, travel, lift, ankle_z, duty=0.55):
    """ступня в цикле шага: опора (назад на travel), перенос (вперёд с подъёмом)."""
    phase %= 1.0
    if phase < duty:
        t = phase / duty
        return travel / 2 - travel * t, ankle_z, 0.0
    t = (phase - duty) / (1 - duty)
    eased = 0.5 - 0.5 * math.cos(math.pi * t)
    return -travel / 2 + travel * eased, ankle_z + lift * math.sin(math.pi * t), -0.25 * math.sin(math.pi * t)


def legs_animations(legs):
    spec = legs.spec
    ankle_z = GROUND + spec['ankle_height']
    poses_of = {}

    def cycle(frames, fps, direction=1, crouch=0.0, lift=None):
        # тело за цикл проходит speed*T, опора 55 %; stride_time < 1 - цикл короче (короткие
        # ноги STRIZH: шаг короче и чаще, animation_cfg пишет fps / stride_time)
        travel = STRIDE_SPEED * (frames / fps) * 0.55 * spec.get('stride_time', 1.0)
        lift = spec['lift'] if lift is None else lift
        poses = []
        for frame in range(frames):
            phase = frame / frames
            bob = -spec['bob'] * (0.5 + 0.5 * math.cos(4 * math.pi * phase)) - crouch
            feet, toes = [], []
            for offset in (0.0, 0.5):
                x, z, toe = gait(phase + offset, travel, lift, ankle_z)
                feet.append((direction * x, z))
                toes.append(toe * direction)
            sway = roll(spec['sway'] * math.sin(2 * math.pi * phase))
            poses.append(legs.pose((0, 0, bob), sway, feet, toes))
        return poses

    def still(frames, crouch=0.0, breathe=0.0):
        poses = []
        for frame in range(frames):
            bob = -crouch - breathe * (0.5 - 0.5 * math.cos(2 * math.pi * frame / frames))
            poses.append(legs.pose((0, 0, bob), IDENTITY, [(1.5, ankle_z), (-1.5, ankle_z)]))
        return poses

    def death(frames, forward, side_tilt):
        poses = []
        for frame in range(frames):
            t = min(1.0, frame / max(1, frames - 1))
            eased = 1 - (1 - t) ** 2
            drop = spec['hip_z'] - (GROUND + spec['ankle_height'] + spec['thigh'] * 0.45)
            rotation = quat_mul(pitch(forward * 0.5 * eased), roll(side_tilt * 0.45 * eased))
            spread = 4 + 6 * eased
            poses.append(legs.pose((0, 0, -drop * eased), rotation, [(spread * 0.6, ankle_z), (-spread, ankle_z)]))
        return poses

    poses_of['BOTH_DEATH1'] = death(15, 1, 0)
    poses_of['BOTH_DEAD1'] = poses_of['BOTH_DEATH1'][-1:]
    poses_of['BOTH_DEATH2'] = death(15, -1, 0)
    poses_of['BOTH_DEAD2'] = poses_of['BOTH_DEATH2'][-1:]
    poses_of['BOTH_DEATH3'] = death(15, 0.3, 1)
    poses_of['BOTH_DEAD3'] = poses_of['BOTH_DEATH3'][-1:]
    poses_of['LEGS_WALKCR'] = cycle(15, 16, crouch=spec['crouch'])
    poses_of['LEGS_WALK'] = cycle(15, 18)
    poses_of['LEGS_RUN'] = cycle(10, 18)
    poses_of['LEGS_BACK'] = cycle(15, 18, direction=-1)
    poses_of['LEGS_SWIM'] = cycle(15, 15)
    jump = [still(1, crouch=spec['crouch'] * (1 - frame / 7))[0] for frame in range(8)]
    land = [still(1, crouch=spec['crouch'] * math.sin(math.pi * frame / 5))[0] for frame in range(6)]
    poses_of['LEGS_JUMP'] = jump
    poses_of['LEGS_LAND'] = land
    poses_of['LEGS_JUMPB'] = jump
    poses_of['LEGS_LANDB'] = land
    poses_of['LEGS_IDLE'] = still(15, breathe=0.6)
    poses_of['LEGS_IDLECR'] = still(15, crouch=spec['crouch'], breathe=0.4)
    turn = []
    for frame in range(8):
        phase = frame / 8
        feet = []
        for offset in (0.0, 0.5):
            local = (phase + offset) % 1.0
            lift = spec['lift'] * 0.6 * max(0.0, math.sin(2 * math.pi * local))
            feet.append((1.5 if offset == 0 else -1.5, ankle_z + lift))
        turn.append(legs.pose((0, 0, 0), IDENTITY, feet))
    poses_of['LEGS_TURN'] = turn

    order = [name for name, _ in DEATHS] + [name for name, _, _ in LEGS]
    for name in order:
        legs.record(name, poses_of[name])
    return [(name, len(poses_of[name])) for name in order]


def torso_animations(root, body):
    """корпус: стойка, отдача, жест, гибель (наклон и оседание)."""
    poses_of = {}
    rest = body.translation.copy()

    def pose(offset=(0, 0, 0), rotation=IDENTITY):
        return {id(body): (rest + np.asarray(offset, dtype=float), rotation)}

    def death(frames, forward, side_tilt):
        return [pose((0, 0, -3 * min(1, f / 10)), quat_mul(pitch(forward * 0.35 * min(1, f / 12)), roll(side_tilt * 0.3 * min(1, f / 12))))
                for f in range(frames)]

    poses_of['BOTH_DEATH1'] = death(15, 1, 0)
    poses_of['BOTH_DEAD1'] = poses_of['BOTH_DEATH1'][-1:]
    poses_of['BOTH_DEATH2'] = death(15, -1, 0)
    poses_of['BOTH_DEAD2'] = poses_of['BOTH_DEATH2'][-1:]
    poses_of['BOTH_DEATH3'] = death(15, 0.4, 1)
    poses_of['BOTH_DEAD3'] = poses_of['BOTH_DEATH3'][-1:]
    poses_of['TORSO_GESTURE'] = [pose(rotation=yaw(0.35 * math.sin(2 * math.pi * f / 20))) for f in range(20)]
    poses_of['TORSO_ATTACK'] = [pose((-1.2 * math.exp(-f * 0.9), 0, 0), pitch(-0.02 * math.exp(-f * 0.9))) for f in range(6)]
    poses_of['TORSO_ATTACK2'] = poses_of['TORSO_ATTACK']
    poses_of['TORSO_DROP'] = [pose(rotation=pitch(0.15 * f / 4)) for f in range(5)]
    poses_of['TORSO_RAISE'] = [pose(rotation=pitch(0.15 * (1 - f / 4))) for f in range(5)]
    poses_of['TORSO_STAND'] = [pose((0, 0, 0.4 * math.sin(2 * math.pi * f / 15))) for f in range(15)]
    poses_of['TORSO_STAND2'] = [pose()]
    order = [name for name, _ in DEATHS] + [name for name, _ in TORSO]
    nodes = collect(root)
    for name in order:
        for node in nodes:
            node.keys[name] = [frame.get(id(node), (node.translation, node.rotation)) for frame in poses_of[name]]
    return [(name, len(poses_of[name])) for name in order]


# ================================================================ STRIZH: мелкие детали

# 29.11.2026: модернизация STRIZH, этап 2 (черновик для согласования, DEVELOPMENT.md). У
# каждой детали есть назначение - она обслуживает систему робота; детали собраны у двигателя,
# суставов, кабины и оружия, между ними гладкая броня. Мелочь (люк двигателя, замки, сетки,
# трафареты, номер) - не геометрией, а рельефом при запекании. Детали - отдельные узлы
# detail_* (проволочная модель рисует их своим цветом). Координаты - единицы Quake в системе
# своего узла: X вперёд, Y влево, Z вверх.
STRIZH_DETAILS = True
STRIZH_THIGH = 12.5           # 29.11.2026: было 18 (ноги втрое выше корпуса)
STRIZH_SHIN = 12.0            # было 17
STRIZH_LEG_WIDTH = 1.1        # толщина ног
STRIZH_BODY_SCALE = 1.35      # корпус и голова крупнее (запись upper/head с этим масштабом)
def arc_points(centre, radius, start_degrees, end_degrees, steps):
    """точки дуги в плоскости XZ (угол от +X к +Z)."""
    return [(centre[0] + radius * math.cos(math.radians(angle)), centre[1] + radius * math.sin(math.radians(angle)))
            for angle in np.linspace(start_degrees, end_degrees, steps)]


# контуры ног STRIZH в плоскости XZ узла (против часовой; бедро - от оси бедра до колена на
# -12.5, голень - от колена до лодыжки на -12), 29.11.2026: фигурные, с вырезами
STRIZH_THIGH_OUTLINE = (arc_points((0, 0), 2.7, 15, 165, 7)
                        + [(-2.85, -1.6), (-2.55, -3.8), (-1.95, -5.9), (-1.45, -7.8), (-1.35, -9.4), (-1.7, -10.9)]
                        + arc_points((0, -12.5), 2.05, 205, 335, 5)
                        + [(2.05, -10.9), (2.5, -8.6), (2.95, -6.0), (3.1, -3.8), (2.95, -1.8)])
STRIZH_SHIN_OUTLINE = (arc_points((0, 0), 2.15, 20, 160, 6)
                       + [(-2.15, -1.6), (-1.75, -4.0), (-1.2, -6.4), (-1.0, -8.2), (-1.15, -10.0)]
                       + arc_points((0, -12.0), 1.55, 205, 335, 5)
                       + [(1.45, -10.2), (1.55, -7.5), (1.75, -4.6), (2.05, -2.2)])
STRIZH_SHIN_PLATE = [(1.7, -1.4), (2.6, -2.6), (3.15, -4.6), (3.05, -7.0), (2.6, -9.2), (1.9, -10.3),
                     (1.45, -9.4), (1.7, -7.2), (1.9, -4.8), (1.75, -2.8)]
STRIZH_ANKLE_PIN = (-3.2, 0.0, -1.0)     # палец гидроцилиндра голеностопа на голени (у колена)
STRIZH_ANKLE_EYE = (-2.9, 0.0, -0.3)     # проушина на пятке
STRIZH_ANKLE_STROKE = (8.54, 12.95)      # расстояние палец - проушина во всех анимациях обеих ног (замер 29.11.2026: 8.54-12.88)

# MOLOT (29.11.2026): проработка по методике (DEVELOPMENT.md, этап 2), molot_details()
MOLOT_DETAILS = True
MOLOT_HEAD_TAG = (-4.0, 5.5, 19.2)       # датчик-прожектор на заднем слое брони крыши слева
# контуры ног в плоскости XZ узла (против часовой; бедро - от оси бедра до колена на -15,
# голень - от колена до лодыжки на -15; колено вперёд)
MOLOT_THIGH_OUTLINE = (arc_points((0, 0), 4.3, 10, 170, 9)
                       + [(-4.4, -2.0), (-4.6, -5.0), (-4.3, -8.5), (-3.8, -11.5)]
                       + arc_points((0, -15), 3.6, 200, 340, 6)
                       + [(3.9, -12.0), (4.7, -9.0), (5.0, -5.5), (4.8, -2.2)])
MOLOT_THIGH_PLATE = [(4.4, -2.6), (4.6, -6.0), (4.4, -9.0), (3.8, -11.8), (4.5, -12.5), (5.4, -10.5), (5.8, -7.5),
                     (5.5, -4.5), (4.6, -1.8)]
MOLOT_SHIN_OUTLINE = (arc_points((0, 0), 3.3, 15, 165, 7)
                      + [(-3.4, -2.5), (-3.0, -6.0), (-2.3, -9.0), (-2.0, -11.5)]
                      + arc_points((0, -15), 2.9, 200, 340, 6)
                      + [(2.4, -11.8), (2.6, -8.5), (3.0, -5.0), (3.3, -2.0)])
MOLOT_KNEE_CAP = [(2.6, 2.6), (3.4, 0.2), (3.0, -3.2), (4.0, -4.6), (5.5, -1.8), (5.6, 1.2), (4.4, 3.6)]
MOLOT_SHIN_PLATE = [(3.0, -4.8), (2.8, -8.0), (2.5, -11.0), (2.2, -13.2), (3.0, -13.8), (4.3, -11.5), (4.6, -8.0), (4.4, -5.4)]
# гидроцилиндры колена по обеим сторонам ноги (y +-5.2, снаружи колпаков осей): корпус на
# пальце сбоку бедра, шток на пальце сбоку голени. Места - перебор по всем анимациям
# (29.11.2026, таз на hip_z 2): ход около 10.1-17.05 (с запасом). За бедром (первый вариант) цилиндры в стойке
# прятались между бедром и голенью. Голеностоп без цилиндров: стопа поворачивается
# относительно голени на 158 градусов, ни одно место не дало хода, при котором шток
# остаётся в корпусе.
MOLOT_KNEE_PIN = (0.0, 0.0, -3.0)
MOLOT_KNEE_EYE = (2.0, 0.0, -5.0)
MOLOT_KNEE_STROKE = (9.9, 17.2)
MOLOT_ACTUATOR_Y = 5.2          # толстые цилиндры проходят снаружи колпаков оси колена (до 3.92)
MOLOT_ACTUATOR_THICKNESS = 1.6  # толще, чем у STRIZH: тяжёлый робот


def petals(part, material, centre, x_start, x_end, radius_start, radius_end, count=8, thickness=0.22,
           coverage=0.82, phase=0.0):
    """лепестки (створки) регулируемого сопла: кольцо трапеций вокруг оси X (сопло смотрит назад).
    coverage - доля шага, занятая створкой (1.0 - вплотную), phase - сдвиг в шагах."""
    centre = np.asarray(centre, dtype=float)
    width = 2 * math.pi / count * coverage
    for index in range(count):
        middle = 2 * math.pi * (index + phase) / count
        points = []
        for x_value, radius in ((x_start, radius_start), (x_end, radius_end)):
            for angle in (middle - width / 2, middle + width / 2):
                for offset in (0.0, thickness):
                    distance = radius + offset
                    points.append((x_value, centre[1] + math.cos(angle) * distance, centre[2] + math.sin(angle) * distance))
        hull(part, material, points)


def rung(part, material, x_value, y_value, z_value, outward, width=1.6, depth=0.7):
    """скоба-ступенька: перекладина и две стойки к борту (outward - +1 влево, -1 вправо)."""
    tip = y_value + outward * depth
    cylinder(part, material, (x_value - width / 2, tip, z_value), (x_value + width / 2, tip, z_value), 0.18, 5, caps=False)
    for end in (-1, 1):
        cylinder(part, material, (x_value + end * width / 2, y_value, z_value), (x_value + end * width / 2, tip, z_value), 0.18, 5, caps=False)


def lathe(part, material, origin, axis, profile, sides=16, smooth=True, closed=False, inward=False, orient=True):
    """тело вращения: профиль [(вдоль оси, радиус)] вокруг оси из origin. smooth - нормали
    усреднены по профилю (купол, тор), иначе каждый отрезок профиля со своими (кольца, фаски;
    у отрезка нормаль (-dr, da): её сторону задаёт порядок точек). inward - видна внутренняя
    сторона (раструб сопла, отражатель фары): у гладкого профиля сторона выбирается по
    радиальной части нормали, порядок точек не важен."""
    origin, axis = np.asarray(origin, dtype=float), np.asarray(axis, dtype=float)
    axis /= np.linalg.norm(axis)
    helper = np.array([0, 0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0, 0])
    side_u = np.cross(axis, helper); side_u /= np.linalg.norm(side_u)
    side_v = np.cross(axis, side_u)
    if not smooth:
        segments = list(zip(profile, profile[1:] + ([profile[0]] if closed else [])))
        for first, second in segments:
            if abs(first[0] - second[0]) + abs(first[1] - second[1]) > 1e-6:
                lathe(part, material, origin, axis, [first, second], sides, True, False, inward, orient=False)
        return
    points = list(profile)
    count = len(points)
    segment_normals = []
    for index in range(count if closed else count - 1):
        (a0, r0), (a1, r1) = points[index], points[(index + 1) % count]
        normal = np.array([-(r1 - r0), a1 - a0])
        length = np.linalg.norm(normal)
        segment_normals.append(normal / length if length > 1e-9 else np.array([0.0, 1.0]))
    if orient and not closed:
        # наружу - радиальная часть нормали в среднем положительна, внутрь - отрицательна
        radial = sum(normal[1] * np.hypot(points[index + 1][0] - points[index][0], points[index + 1][1] - points[index][1])
                     for index, normal in enumerate(segment_normals))
        if (radial < 0) != inward and abs(radial) > 1e-9:
            segment_normals = [-normal for normal in segment_normals]
    vertex_normals = []
    for index in range(count):
        near = []
        if closed or index > 0:
            near.append(segment_normals[index - 1])
        if closed or index < count - 1:
            near.append(segment_normals[index % len(segment_normals)])
        normal = np.sum(near, axis=0)
        normal /= max(np.linalg.norm(normal), 1e-9)
        vertex_normals.append(normal)
    positions, normals, uvs, faces = [], [], [], []
    rings = count + (1 if closed else 0)
    for ring in range(rings):
        along, radius = points[ring % count]
        normal_along, normal_radial = vertex_normals[ring % count]
        for step in range(sides + 1):
            angle = 2 * math.pi * step / sides
            direction = side_u * math.cos(angle) + side_v * math.sin(angle)
            positions.append(origin + axis * along + direction * radius)
            normals.append(axis * normal_along + direction * normal_radial)
            uvs.append((step / sides, along / 8.0))
    for ring in range(rings - 1):
        for step in range(sides):
            a = ring * (sides + 1) + step
            b, c, d = a + 1, a + sides + 2, a + sides + 1
            faces += [(a, b, c), (a, c, d)]
    # обход - по нормали: проверка по самому большому треугольнику
    point_array = np.asarray(positions)
    best, best_area = faces[0], 0
    for face in faces:
        area = np.linalg.norm(np.cross(point_array[face[1]] - point_array[face[0]], point_array[face[2]] - point_array[face[0]]))
        if area > best_area:
            best, best_area = face, area
    if best_area < 1e-12:
        return
    face_normal = np.cross(point_array[best[1]] - point_array[best[0]], point_array[best[2]] - point_array[best[0]])
    if np.dot(face_normal, normals[best[0]] + normals[best[1]] + normals[best[2]]) < 0:
        faces = [(face[0], face[2], face[1]) for face in faces]
    part.add(material, positions, normals, uvs, faces)


def torus(part, material, centre, axis, major, minor, segments=16, sides=8):
    """кольцо с отверстием (проушина): круг сечения minor вокруг оси на расстоянии major."""
    profile = [(minor * math.sin(2 * math.pi * k / sides), major + minor * math.cos(2 * math.pi * k / sides)) for k in range(sides)]
    lathe(part, material, centre, axis, profile, segments, smooth=True, closed=True)


def bolt(part, centre, axis, radius=0.17, height=0.18, material='metal'):
    """головка болта: шестигранник с фаской."""
    centre, axis = np.asarray(centre, dtype=float), np.asarray(axis, dtype=float)
    axis /= np.linalg.norm(axis)
    lathe(part, material, centre, axis, [(0.0, radius), (height * 0.7, radius), (height, radius * 0.7), (height, 0.0)], 6, smooth=False)


def hose(part, material, points, radius=0.3, sides=6, clamps=()):
    """шланг по ломаной: отрезки-цилиндры, на стыках шарики; хомуты - номера точек."""
    points = [np.asarray(point, dtype=float) for point in points]
    for first, second in zip(points, points[1:]):
        cylinder(part, material, first, second, radius, sides, caps=False)
    for point in points[1:-1]:
        lathe(part, material, point - np.array([0, 0, radius]), (0, 0, 1),
              [(0, 0.0), (radius * 0.3, radius * 0.75), (radius, radius), (radius * 1.7, radius * 0.75), (radius * 2, 0.0)], sides)
    for index in clamps:
        direction = points[min(index + 1, len(points) - 1)] - points[max(index - 1, 0)]
        centre = points[index]
        cylinder(part, 'metal', centre - direction / np.linalg.norm(direction) * 0.18,
                 centre + direction / np.linalg.norm(direction) * 0.18, radius * 1.45, sides)


def hose_cover(part, points, outward, width=0.8, height=0.5, material='cover_blue', fittings=True):
    """шланги в металлическом кожухе (29.11.2026: открытые шланги легко повредить): короб
    трапециевидного сечения по ломаной points, лежащий на поверхности (points - на ней,
    outward - нормаль поверхности, одна или своя у каждой точки); на изломах - круглые
    поворотные вставки, посередине длинных отрезков - стяжки с болтами, на концах - штуцеры:
    шланг входит в деталь, а не висит в воздухе."""
    points = [np.asarray(point, dtype=float) for point in points]
    if np.ndim(outward) == 1:
        outward = [outward] * len(points)
    normals = [np.asarray(normal, dtype=float) / np.linalg.norm(normal) for normal in outward]
    for index, (first, second) in enumerate(zip(points, points[1:])):
        direction = second - first
        length = np.linalg.norm(direction)
        if length < 1e-6:
            continue
        direction /= length
        up = normals[index] + normals[index + 1]
        up -= direction * np.dot(up, direction)
        up /= np.linalg.norm(up)
        side = np.cross(up, direction)
        corners = []
        for end in (first, second):
            for along in (-1, 1):
                corners.append(end + side * along * width / 2)
                corners.append(end + side * along * (width / 2 - height * 0.35) + up * height)
        hull(part, material, [tuple(corner) for corner in corners])
        if length > 2.4:                                         # стяжка посередине
            middle = (first + second) / 2
            strap = [middle + direction * along * 0.2 + side * across * (width / 2 + 0.08) + up * lift
                     for along in (-1, 1) for across in (-1, 1) for lift in (-0.02, height + 0.08)]
            hull(part, 'metal', [tuple(point) for point in strap])
            for across in (-1, 1):
                bolt(part, middle + side * across * (width / 2 + 0.22), up, 0.1, 0.1)
    for index in range(1, len(points) - 1):                     # поворотные вставки на изломах
        cylinder(part, material, points[index] - normals[index] * 0.02, points[index] + normals[index] * height,
                 width / 2, 12)
        cylinder(part, 'metal', points[index] + normals[index] * height, points[index] + normals[index] * (height + 0.06),
                 width * 0.3, 10)
    if fittings:
        for index, neighbour in ((0, 1), (len(points) - 1, len(points) - 2)):   # штуцеры на концах
            point, normal = points[index], normals[index]
            direction = point - points[neighbour]
            direction -= normal * np.dot(direction, normal)
            direction /= np.linalg.norm(direction)
            box_points = [point + direction * along + np.cross(normal, direction) * across * width * 0.65 + normal * lift
                          for along in (-0.15, 0.45) for across in (-1, 1) for lift in (-0.02, height * 1.25)]
            hull(part, 'metal', [tuple(corner) for corner in box_points])
            cylinder(part, 'dark', point + direction * 0.45 + normal * height * 0.6,
                     point + direction * 0.65 + normal * height * 0.6, width * 0.32, 8)
            bolt(part, point + direction * 0.15 + normal * height * 1.25, normal, 0.12, 0.1)


def plate(part, material, corners, thickness=0.25, outward=(0, 0, 1), bevel=0.15):
    """накладной бронелист: четырёхугольник corners на поверхности, толщина наружу, фаска."""
    corners = [np.asarray(corner, dtype=float) for corner in corners]
    outward = np.asarray(outward, dtype=float); outward /= np.linalg.norm(outward)
    centre = sum(corners) / len(corners)
    top = [centre + (corner - centre) * (1 - bevel / max(np.linalg.norm(corner - centre), 1e-6)) + outward * thickness for corner in corners]
    hull(part, material, [tuple(corner) for corner in corners] + [tuple(point) for point in top])


def _ear_clip(points):
    """треугольники многоугольника (точки 2D против часовой стрелки), отсечение ушей."""
    indices = list(range(len(points)))
    triangles = []

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(point, a, b, c):
        return cross(a, b, point) >= -1e-9 and cross(b, c, point) >= -1e-9 and cross(c, a, point) >= -1e-9

    guard = 0
    while len(indices) > 3 and guard < 10000:
        guard += 1
        for position in range(len(indices)):
            previous, current, following = indices[position - 1], indices[position], indices[(position + 1) % len(indices)]
            a, b, c = points[previous], points[current], points[following]
            if cross(a, b, c) <= 1e-9:
                continue                    # вогнутый угол
            if any(inside(points[other], a, b, c) for other in indices if other not in (previous, current, following)):
                continue
            triangles.append((previous, current, following))
            indices.pop(position)
            break
        else:
            break
    if len(indices) == 3:
        triangles.append(tuple(indices))
    return triangles


def _add_oriented(part, material, positions, normals, uvs, faces):
    """треугольники, обращённые лицом по нормалям своих вершин."""
    points = np.asarray(positions, dtype=float)
    vectors = np.asarray(normals, dtype=float)
    oriented = []
    for a, b, c in faces:
        face = np.cross(points[b] - points[a], points[c] - points[a])
        oriented.append((a, b, c) if np.dot(face, vectors[a] + vectors[b] + vectors[c]) >= 0 else (a, c, b))
    part.add(material, positions, normals, uvs, oriented)


def outline_plate(part, material, outline, y_min, y_max, bevel=0.3, sharp_angle=40.0):
    """плита по контуру в плоскости XZ (точки против часовой стрелки, если смотреть с +Y;
    контур может быть вогнутым - вырезы, кривые), вытянутая по Y от y_min до y_max, с
    фаской bevel по обоим краям. На изгибах контура меньше sharp_angle нормали боковин
    плавные (кривая читается как кривая), на острых углах - раздельные."""
    outline = [np.asarray(point, dtype=float) for point in outline]
    count = len(outline)
    edge_normals = []
    for index in range(count):
        a, b = outline[index], outline[(index + 1) % count]
        direction = b - a
        normal = np.array([direction[1], -direction[0]])        # наружу для обхода против часовой
        edge_normals.append(normal / (np.linalg.norm(normal) + 1e-12))
    # вершинные нормали контура и признак острого угла
    vertex_normals, sharp = [], []
    for index in range(count):
        before, after = edge_normals[index - 1], edge_normals[index]
        angle = math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(before, after))))))
        sharp.append(angle > sharp_angle)
        average = before + after
        vertex_normals.append(average / (np.linalg.norm(average) + 1e-12))
    # контур крышек: внутрь на фаску (по биссектрисе, с поправкой на угол)
    inset = []
    for index in range(count):
        before, after = edge_normals[index - 1], edge_normals[index]
        bisector = vertex_normals[index]
        scale = 1.0 / max(0.35, float(np.dot(bisector, after)))
        inset.append(outline[index] - bisector * bevel * scale)

    def v3(point, y_value):
        return (point[0], y_value, point[1])

    # боковины: от y_min + bevel до y_max - bevel, нормали по рёбрам/вершинам
    low, high = y_min + bevel, y_max - bevel
    for index in range(count):
        following = (index + 1) % count
        a, b = outline[index], outline[following]
        normal_a = edge_normals[index] if sharp[index] else vertex_normals[index]
        normal_b = edge_normals[index] if sharp[following] else vertex_normals[following]
        na, nb = (normal_a[0], 0.0, normal_a[1]), (normal_b[0], 0.0, normal_b[1])
        quad = [v3(a, low), v3(b, low), v3(b, high), v3(a, high)]
        _add_oriented(part, material, quad, [na, nb, nb, na], planar_uv(quad, na), [(0, 2, 1), (0, 3, 2)])
        # фаски: от боковины к контуру крышки, нормаль - среднее боковины и крышки
        for y_edge, y_cap, cap_sign, winding in ((high, y_max, 1.0, ((0, 1, 2), (0, 2, 3))), (low, y_min, -1.0, ((0, 2, 1), (0, 3, 2)))):
            ia, ib = inset[index], inset[following]
            strip = [v3(a, y_edge), v3(b, y_edge), v3(ib, y_cap), v3(ia, y_cap)]
            def blend(normal):
                vector = np.array([normal[0], cap_sign, normal[2]]); return tuple(vector / np.linalg.norm(vector))
            normals = [blend(na), blend(nb), blend(nb), blend(na)]
            _add_oriented(part, material, strip, normals, planar_uv(strip, normals[0]), [winding[0], winding[1]])
    # крышки
    triangles = _ear_clip([tuple(point) for point in inset])
    for y_cap, cap_sign in ((y_max, 1.0), (y_min, -1.0)):
        cap = [v3(point, y_cap) for point in inset]
        faces = [(a, b, c) if cap_sign < 0 else (a, c, b) for a, b, c in triangles]
        _add_oriented(part, material, cap, [(0.0, cap_sign, 0.0)] * count, planar_uv(cap, (0, cap_sign, 0)), faces)


def nozzle(part, centre_y, centre_z, start_x=-13.8):
    """сопло как у образца (War Robots): фланец с болтами, кожух с бандажами и рёбрами,
    приводы и лепестки регулируемого сопла, внутри раструб цвета побежалости, лопатки
    турбины перед раскалённым горлом и обтекатель. Ось - назад (-X)."""
    origin, axis = np.array([start_x, centre_y, centre_z]), np.array([-1.0, 0, 0])
    side_u = np.array([0, 1.0, 0]); side_v = np.array([0, 0, 1.0])

    def at(along, radius, angle):
        return origin + axis * along + (side_u * math.cos(angle) + side_v * math.sin(angle)) * radius

    lathe(part, 'dark', origin, axis, [(0.0, 3.05), (0.45, 3.05), (0.45, 2.62), (1.2, 2.64), (1.2, 2.84), (1.6, 2.84),
                                       (1.6, 2.66), (2.5, 2.7), (2.5, 2.88), (2.85, 2.88), (2.85, 2.72), (3.1, 2.64)], 24, smooth=False)
    for index in range(12):
        angle = 2 * math.pi * (index + 0.5) / 12
        bolt(part, at(0.45, 2.84, angle), axis, 0.13, 0.14)
    for index in range(8):                                   # рёбра кожуха между бандажами
        angle = 2 * math.pi * index / 8
        across = (side_u * -math.sin(angle) + side_v * math.cos(angle)) * 0.09
        points = []
        for along in (1.6, 2.5):
            for radius in (2.6, 2.86):
                base = at(along, radius, angle)
                points += [tuple(base + across), tuple(base - across)]
        hull(part, 'metal', points)
    for index in range(4):                                   # приводы лепестков
        angle = 2 * math.pi * (index + 0.5) / 4
        cylinder(part, 'metal', at(1.7, 3.05, angle), at(2.9, 3.0, angle), 0.2, 8)
        cylinder(part, 'chrome', at(2.9, 3.0, angle), at(3.6, 2.68, angle), 0.11, rod_shader.ROD_MIN_SIDES)   # до створок
    # створки (29.11.2026, по образцу сопла Су-27): 24 основные вплотную, поверх стыков 24 узкие
    # уплотнительные; конус сильнее прежнего (радиус 2,66 -> 2,16 на длине 1,6, было 2,62 -> 2,32 на 1,3)
    flap_start, flap_end = start_x - 3.0, start_x - 4.6
    petals(part, 'heat_metal', (0, centre_y, centre_z), flap_start, flap_end, 2.6, 2.1, count=24, thickness=0.09, coverage=1.0)
    petals(part, 'heat_metal', (0, centre_y, centre_z), flap_start - 0.05, flap_end + 0.08, 2.69, 2.2, count=24, thickness=0.07,
           coverage=0.5, phase=0.5)
    # раструб: снаружи металл цвета побежалости, ближе к горлу раскалён (светится)
    lathe(part, 'heat_metal', origin, axis, [(3.1, 2.46), (2.2, 2.2), (1.55, 1.88)], 24, inward=True)
    lathe(part, 'engine_glow', origin, axis, [(1.55, 1.88), (1.2, 1.72), (0.95, 1.6), (0.85, 1.2), (0.8, 0.6)], 24, inward=True)
    lathe(part, 'dark', origin, axis, [(0.8, 0.62), (1.25, 0.5), (1.75, 0.22), (1.9, 0.0)], 16)
    for index in range(10):                                  # лопатки турбины
        angle = 2 * math.pi * index / 10
        twist = 0.35
        points = []
        for radius in (0.55, 1.55):
            for along, offset in ((1.0, -twist / 2), (1.25, twist / 2)):
                base = at(along, radius, angle + offset * 0.5)
                points.append(tuple(base))
                points.append(tuple(base + (side_u * -math.sin(angle) + side_v * math.cos(angle)) * 0.08))
        hull(part, 'dark', points)


def lens_disc(part, material, centre, axis, radius, sides=24, up=(0, 0, 1.0)):
    """круглое стекло светильника: плоский круг, uv во весь квадрат 0..1, верх картинки - up."""
    centre, axis = np.asarray(centre, dtype=float), np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    up = np.asarray(up, dtype=float)
    if abs(np.dot(up, axis)) > 0.9:
        up = np.array([1.0, 0, 0])
    right = np.cross(up, axis); right /= np.linalg.norm(right)
    up = np.cross(axis, right)
    positions, normals, uvs, faces = [centre], [axis], [(0.5, 0.5)], []
    for step in range(sides):
        angle = 2 * math.pi * step / sides
        positions.append(centre + (right * math.cos(angle) + up * math.sin(angle)) * radius)
        normals.append(axis)
        uvs.append((0.5 + 0.5 * math.cos(angle), 0.5 - 0.5 * math.sin(angle)))
    faces = [(0, 1 + step, 1 + (step + 1) % sides) for step in range(sides)]
    normal = np.cross(positions[faces[0][1]] - positions[0], positions[faces[0][2]] - positions[0])
    if np.dot(normal, axis) < 0:
        faces = [(face[0], face[2], face[1]) for face in faces]
    part.add(material, positions, normals, uvs, faces)


def led_strip(part, centre, axis, width, height, up=(0, 0, 1.0), rows=1, frame=0.12, material='lamp_led'):
    """светодиодная панель (30.11.2026, по образцу пользователя): тёмная рамка и плоское стекло
    lamp_led с рядами круглых отражателей. rows=1 берёт один ряд из 2x6 картинки (полоса 6:1),
    rows=2 - всю картинку."""
    centre, axis = np.asarray(centre, dtype=float), np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    up = np.asarray(up, dtype=float)
    right = np.cross(up, axis); right /= np.linalg.norm(right)
    up = np.cross(axis, right)
    depth = max(frame * 2, 0.1)
    corners = []
    for side_right in (-1, 1):
        for side_up in (-1, 1):
            for along in (-depth, 0.0):
                corners.append(tuple(centre + right * side_right * (width / 2 + frame) + up * side_up * (height / 2 + frame) + axis * along))
    hull(part, 'dark', corners)
    face = centre + axis * 0.02
    positions = [face - right * width / 2 - up * height / 2, face + right * width / 2 - up * height / 2,
                 face + right * width / 2 + up * height / 2, face - right * width / 2 + up * height / 2]
    v_top = 0.5 if rows == 1 else 1.0
    uvs = [(0.0, v_top), (1.0, v_top), (1.0, 0.0), (0.0, 0.0)]
    faces = [(0, 1, 2), (0, 2, 3)]
    normal = np.cross(positions[1] - positions[0], positions[2] - positions[0])
    if np.dot(normal, axis) < 0:
        faces = [(0, 2, 1), (0, 3, 2)]
    part.add(material, positions, [axis] * 4, uvs, faces)


def headlight(part, origin, axis, scale=1.0):
    """фара (30.11.2026, по образцу пользователя - круглая фара с рифлёным стеклом): корпус с
    ободом (dark), светлое кольцо обода (metal), утопленное рифлёное стекло (lamp_lens,
    светится, рисунок - lamp_textures.lamp_lens). До этого внутри был однотонный светящийся
    отражатель с лампой за прозрачным стеклом."""
    profile = [(0.0, 0.75), (0.2, 0.95), (1.3, 0.95), (1.45, 1.02), (1.6, 1.02), (1.6, 0.86)]
    lathe(part, 'dark', origin, axis, [(a * scale, r * scale) for a, r in profile], 24, smooth=False)
    lathe(part, 'metal', origin, axis, [(a * scale, r * scale) for a, r in ((1.6, 1.02), (1.68, 0.97), (1.68, 0.9), (1.6, 0.86))], 24, smooth=False)
    lathe(part, 'dark', origin, axis, [(a * scale, r * scale) for a, r in ((1.6, 0.86), (1.5, 0.86))], 24, smooth=False, inward=True)
    lens_disc(part, 'lamp_lens', np.asarray(origin, dtype=float) + np.asarray(axis, dtype=float) / np.linalg.norm(axis) * 1.5 * scale,
              axis, 0.86 * scale)


def strizh_details():
    """детали STRIZH: {узел: Part} для корпуса и кабины, функции (sign) -> Part для ног.
    29.11.2026, второй проход (фотореалистичная проработка по образцам): сопла как у War
    Robots, проушины-кольца, фары со стеклом и отражателем, кабина со стеклом, креслом,
    пультами и мигающими огоньками, накладные бронелисты, болты, кабели, кожухи суставов."""
    body = Part()
    # ---- корма: два сопла, козырёк, горловина топлива, габариты, камера
    for sign in (1, -1):
        nozzle(body, sign * 3.0, 8.0)
    hull(body, 'metal', [(-13.9, -5.6, 11.0), (-13.9, 5.6, 11.0), (-17.0, -5.2, 11.0), (-17.0, 5.2, 11.0),
                         (-13.9, -5.6, 11.6), (-13.9, 5.6, 11.6), (-16.8, -5.0, 11.4), (-16.8, 5.0, 11.4)])
    for x_value in (-14.6, -15.6, -16.5):
        for y_value in (-4.4, 4.4):
            bolt(body, (x_value, y_value, 11.5), (0, 0, 1), 0.15, 0.14)
    lathe(body, 'dark', (-11.5, -5.4, 10.4), (0, -1, 0), [(0.0, 0.95), (0.6, 0.95), (0.6, 1.12), (0.75, 1.12), (0.75, 0.0)], 16, smooth=False)
    lathe(body, 'accent', (-11.5, -6.15, 10.4), (0, -1, 0), [(0.0, 1.0), (0.22, 1.0), (0.3, 0.9), (0.3, 0.0)], 16, smooth=False)
    box(body, 'dark', (-11.5, -6.5, 10.4), (0.5, 0.2, 1.3))
    for index in range(6):
        angle = 2 * math.pi * index / 6
        bolt(body, (-11.5 + 1.35 * math.cos(angle), -5.42, 10.4 + 1.35 * math.sin(angle)), (0, -1, 0), 0.12, 0.12)
    for sign in (1, -1):
        box(body, 'dark', (-14.1, sign * 4.7, 12.2), (0.45, 1.2, 0.75), bevel=0.12)
        # 30.11.2026: задний фонарь - стекло lamp_tail с призмами (было: красная плашка под стеклом)
        led_strip(body, (-14.34, sign * 4.7, 12.2), (-1, 0, 0), 1.0, 0.56, rows=2, frame=0.05, material='lamp_tail')
    box(body, 'dark', (-14.25, 0, 12.25), (0.6, 1.3, 0.95), bevel=0.15)
    lathe(body, 'dark', (-14.5, 0, 12.25), (-1, 0, 0), [(0.0, 0.42), (0.25, 0.42), (0.25, 0.3)], 12, smooth=False)
    lathe(body, 'canopy', (-14.72, 0, 12.25), (-1, 0, 0), [(0.0, 0.3), (0.08, 0.2), (0.1, 0.0)], 12)
    # ---- крыша: проушины-кольца на площадках, накладные бронелисты с болтами
    for x_value in (-7.6, 4.6):
        for sign in (1, -1):
            box(body, 'metal', (x_value, sign * 4.9, 13.72), (1.5, 1.1, 0.45), bevel=0.15)
            box(body, 'dark', (x_value, sign * 4.9, 14.0), (0.5, 0.42, 0.3), bevel=0.08)
            torus(body, 'metal', (x_value, sign * 4.9, 14.75), (0, 1, 0), 0.62, 0.2, 16, 8)
            for dx in (-0.55, 0.55):
                bolt(body, (x_value + dx, sign * 4.9, 13.95), (0, 0, 1), 0.12, 0.1)
    for sign in (1, -1):
        corners = [(-6.4, sign * 2.3, 13.5), (3.8, sign * 2.3, 13.5), (3.8, sign * 5.4, 13.5), (-6.4, sign * 5.4, 13.5)]
        plate(body, 'paint', corners, 0.22, (0, 0, 1), 0.2)
        for x_value in (-6.0, -1.3, 3.4):
            for y_value in (2.65, 5.05):
                bolt(body, (x_value, sign * y_value, 13.72), (0, 0, 1), 0.14, 0.12)
    # ---- борта: накладные листы на левом борту за воздухозаборником, болты по стыку с
    # двигательным блоком, ящик ЗИП справа, скобы и поручень слева
    plate(body, 'paint', [(-4.2, 7.15, 4.0), (-4.2, 6.55, 11.8), (-8.4, 6.55, 11.8), (-8.4, 7.15, 4.0)], 0.22, (0, 1, 0.08), 0.2)
    for z_value in (4.6, 8.0, 11.2):
        for x_value in (-4.6, -8.0):
            bolt(body, (x_value, 7.4 - (z_value - 4.0) * 0.077, z_value), (0, 1, 0.08), 0.14, 0.12)
    for sign in (1, -1):
        for z_value in (5.0, 7.0, 9.0, 11.0):
            bolt(body, (-9.05, sign * 5.6, z_value), (0, sign, 0), 0.15, 0.13)
    box(body, 'paint', (-7.0, -7.7, 6.4), (3.8, 1.2, 3.0), bevel=0.3)
    for x_value in (-8.2, -5.8):
        box(body, 'accent', (x_value, -8.35, 6.9), (0.5, 0.15, 0.9))
        lathe(body, 'metal', (x_value, -8.4, 5.6), (0, -1, 0), [(0.0, 0.2), (0.12, 0.2), (0.12, 0.0)], 6, smooth=False)
    for index, z_value in enumerate((4.0, 6.6, 9.2, 11.8)):
        rung(body, 'accent', -9.6 + index * 0.3, 7.3 - index * 0.38, z_value, 1)
    cylinder(body, 'accent', (-8.0, 6.4, 15.2), (3.5, 6.4, 15.2), 0.2, 8)
    for x_value in (-8.0, -2.2, 3.5):
        cylinder(body, 'accent', (x_value, 6.2, 13.4), (x_value, 6.4, 15.2), 0.18, 8, caps=False)
    # ---- кабели: к пилонам оружия, от хребта к антенне, к голове
    # 29.11.2026: шланги и кабели убраны (29.11.2026 сняты и кожухи hose_cover())
    # ---- фары, дымовые гранатомёты
    # 30.11.2026: купол связи (-7.3, -5.0) убран: он стоял на площадке проушины, кольцо торчало
    # из его макушки, и вместе они выглядели как колокол с петлёй
    for sign in (1, -1):
        # лоб корпуса - плоскость x 13.78: отражатель (глубина 0.55..1.55) целиком перед ней,
        # иначе лоб закрывает его середину и фара выглядит тёмной
        headlight(body, (13.3, sign * 2.2, 6.6), (1, 0, 0))
        box(body, 'dark', (14.15, sign * 2.2, 7.75), (1.3, 1.9, 0.18))                  # козырёк фары
    for sign in (1, -1):
        box(body, 'dark', (3.4, sign * 6.0, 12.9), (3.8, 1.3, 0.8), bevel=0.2)
        for x_value in (2.2, 3.4, 4.6):
            start = np.array([x_value, sign * 6.1, 13.1])
            end = np.array([x_value + 0.5, sign * 7.1, 14.5])
            cylinder(body, 'dark', start, end, 0.45, 10, caps=False)
            lathe(body, 'dark', end, end - start, [(0.0, 0.45), (0.0, 0.3), (-0.3, 0.3), (-0.3, 0.0)], 10, smooth=False)
            bolt(body, (x_value, sign * 5.4, 13.35), (0, 0, 1), 0.1, 0.08)
    # ---- кабина в носу: прозрачные стёкла в раме, кресло, пульты, экраны, мигающие огоньки
    shoulder_back, shoulder_front = (6.0, 5.5, 10.0), (13.0, 2.9, 9.4)
    roof_back, roof_front = (5.5, 4.6, 13.3), (10.6, 2.45, 12.2)
    for sign in (1, -1):
        def mirror(point, sign=sign):
            return (point[0], point[1] * sign, point[2])
        # стенка до плеча
        hull(body, 'paint', [(6.0, sign * 6.0, 8.0), (13.6, sign * 3.0, 8.0), mirror(shoulder_back), mirror(shoulder_front),
                             (6.0, sign * 5.5, 8.0), (13.3, sign * 2.5, 8.0), (6.0, sign * 5.0, 10.0), (12.8, sign * 2.4, 9.4)])
        # боковое стекло (тонкий прозрачный слой) и стойки рамы
        side_points = [mirror(shoulder_back), mirror(shoulder_front), mirror(roof_front), mirror(roof_back)]
        inward = np.array([0, -sign * 0.12, 0])
        hull(body, 'canopy', [tuple(np.array(point)) for point in side_points] + [tuple(np.array(point) + inward) for point in side_points])
        for first, second in ((shoulder_back, shoulder_front), (shoulder_front, roof_front), (roof_front, roof_back), (roof_back, shoulder_back)):
            cylinder(body, 'metal', mirror(first), mirror(second), 0.2, 8)
    windshield = [roof_front, shoulder_front, (13.0, -2.9, 9.4), (10.6, -2.45, 12.2)]
    hull(body, 'canopy', [tuple(point) for point in windshield] + [(point[0] - 0.12, point[1], point[2] - 0.05) for point in windshield])
    cylinder(body, 'metal', roof_front, (10.6, -2.45, 12.2), 0.22, 8)
    cylinder(body, 'metal', shoulder_front, (13.0, -2.9, 9.4), 0.22, 8)
    cylinder(body, 'metal', (13.0, 0, 9.45), (10.6, 0, 12.25), 0.14, 6)                       # средняя стойка
    hull(body, 'paint', [(5.4, -4.7, 13.45), (5.4, 4.7, 13.45), (10.6, -2.5, 12.25), (10.6, 2.5, 12.25),
                         (5.4, -4.5, 13.0), (5.4, 4.5, 13.0), (10.4, -2.3, 11.85), (10.4, 2.3, 11.85)])      # крыша кабины
    hull(body, 'paint', [(13.0, -2.9, 9.4), (13.0, 2.9, 9.4), (13.6, -3.0, 8.0), (13.6, 3.0, 8.0),
                         (12.6, -2.6, 9.4), (12.6, 2.6, 9.4), (13.1, -2.7, 8.0), (13.1, 2.7, 8.0)])          # передняя стенка
    box(body, 'dark', (9.3, 0, 8.1), (7.6, 8.6, 0.2))                                                       # пол
    # кресло
    box(body, 'dark', (7.7, 0, 8.75), (1.9, 1.7, 1.1), bevel=0.15)
    box(body, 'seat', (7.85, 0, 9.5), (2.0, 2.0, 0.45), bevel=0.15)
    hull(body, 'seat', [(6.55, -1.0, 9.6), (6.55, 1.0, 9.6), (6.15, -0.9, 12.3), (6.15, 0.9, 12.3),
                        (7.1, -1.0, 9.7), (7.1, 1.0, 9.7), (6.65, -0.9, 12.3), (6.65, 0.9, 12.3)])
    for sign in (1, -1):
        hull(body, 'seat', [(6.6, sign * 0.9, 9.8), (6.25, sign * 0.85, 11.9), (7.3, sign * 1.05, 9.9), (6.95, sign * 1.0, 11.8),
                            (6.6, sign * 1.25, 9.8), (6.25, sign * 1.15, 11.9), (7.3, sign * 1.35, 9.9), (6.95, sign * 1.3, 11.8)])
        box(body, 'dark', (8.1, sign * 1.35, 10.25), (1.8, 0.4, 0.3), bevel=0.08)                        # подлокотник
        cylinder(body, 'dark', (8.7, sign * 1.35, 10.4), (8.85, sign * 1.35, 11.15), 0.12, 8)          # ручка
        box(body, 'dark', (8.9, sign * 1.35, 11.25), (0.3, 0.25, 0.3), bevel=0.06)
        box(body, 'blink_red' if sign > 0 else 'blink_green', (8.95, sign * 1.35, 11.42), (0.12, 0.12, 0.06))
        hull(body, 'accent', [(6.45, sign * 0.55, 12.2), (6.5, sign * 0.4, 12.2), (7.95, sign * 0.35, 9.75), (7.95, sign * 0.5, 9.75),
                              (6.55, sign * 0.55, 12.2), (8.05, sign * 0.45, 9.75)])                       # ремень
    box(body, 'seat', (6.2, 0, 12.6), (0.55, 1.3, 0.75), bevel=0.15)                                       # подголовник
    # приборная доска под стеклом: наклонная панель, два экрана, ряд огоньков, тумблеры
    hull(body, 'dark', [(10.6, -2.3, 9.0), (10.6, 2.3, 9.0), (11.2, -2.2, 10.7), (11.2, 2.2, 10.7),
                        (12.6, -2.5, 9.0), (12.6, 2.5, 9.0), (12.2, -2.3, 10.0), (12.2, 2.3, 10.0)])
    for sign in (1, -1):
        hull(body, 'metal', [(10.86, sign * 0.3, 9.75), (10.86, sign * 1.9, 9.75), (11.12, sign * 0.3, 10.55), (11.12, sign * 1.9, 10.55),
                             (10.98, sign * 0.3, 9.72), (10.98, sign * 1.9, 9.72), (11.24, sign * 0.3, 10.52), (11.24, sign * 1.9, 10.52)])
        hull(body, 'screen', [(10.8, sign * 0.42, 9.86), (10.8, sign * 1.78, 9.86), (11.03, sign * 0.42, 10.45), (11.03, sign * 1.78, 10.45),
                              (10.86, sign * 0.42, 9.84), (10.86, sign * 1.78, 9.84), (11.09, sign * 0.42, 10.43), (11.09, sign * 1.78, 10.43)])
    for index, material in enumerate(('blink_green', 'blink_amber', 'blink_red', 'blink_blue', 'blink_green', 'blink_amber', 'blink_red')):
        box(body, material, (10.72, -1.5 + index * 0.5, 9.4), (0.1, 0.16, 0.12))
    for index in range(5):
        cylinder(body, 'metal', (10.68, -1.0 + index * 0.5, 9.15), (10.4, -1.0 + index * 0.5, 9.2), 0.06, 6)
    # боковые пульты вдоль стенок с кнопками
    for sign in (1, -1):
        box(body, 'dark', (9.6, sign * 3.05, 9.15), (3.4, 1.0, 1.4), bevel=0.12)
        for index in range(4):
            material = ('blink_amber', 'blink_blue', 'blink_green', 'blink_red')[(index + (sign > 0)) % 4]
            box(body, material, (8.6 + index * 0.65, sign * 2.68, 9.9), (0.18, 0.12, 0.08))
            box(body, 'metal', (8.6 + index * 0.65, sign * 2.95, 9.88), (0.3, 0.3, 0.1), bevel=0.04)
    # потолочная панель
    box(body, 'dark', (8.0, 0, 12.55), (2.4, 2.6, 0.25), bevel=0.06)
    for index, material in enumerate(('blink_blue', 'blink_red', 'blink_amber')):
        box(body, material, (8.0 + (index - 1) * 0.6, 0.0, 12.4), (0.15, 0.15, 0.06))

    head = Part()
    # прожектор на крыше датчика: вилка, ось, корпус со стеклом
    box(head, 'dark', (0.5, 0, 4.35), (1.2, 1.4, 0.5), bevel=0.12)
    for sign in (1, -1):
        hull(head, 'metal', [(0.1, sign * 0.95, 4.5), (0.9, sign * 0.95, 4.5), (0.5, sign * 0.95, 5.5),
                             (0.1, sign * 0.75, 4.5), (0.9, sign * 0.75, 4.5), (0.5, sign * 0.75, 5.5)])
    cylinder(head, 'metal', (0.5, -1.0, 5.25), (0.5, 1.0, 5.25), 0.14, 8)
    headlight(head, (-0.1, 0, 5.25), (1, 0, 0), 0.62)
    for sign in (1, -1):
        bolt(head, (-1.6, sign * 2.2, 4.08), (0, 0, 1), 0.12, 0.1)
        bolt(head, (1.8, sign * 1.7, 3.95), (0, 0, 1), 0.12, 0.1)

    kt, ks, wide = STRIZH_THIGH / 18.0, STRIZH_SHIN / 17.0, STRIZH_LEG_WIDTH     # пропорции ног (strizh())

    def thigh(sign):
        part = Part()
        # колпак на наружном торце оси бедра с кольцом болтов (ось меньше - колпак меньше)
        lathe(part, 'metal', (0, 2.5 * sign, 0), (0, sign, 0), [(0.0, 1.95), (0.2, 1.95), (0.32, 1.6), (0.42, 1.0), (0.46, 0.0)], 20)
        for index in range(8):
            angle = 2 * math.pi * index / 8
            bolt(part, (1.4 * math.cos(angle), 2.8 * sign, 1.4 * math.sin(angle)), (0, sign, 0), 0.13, 0.1)
        for x_value, z_value in ((2.2, -3.0), (1.6, -9.6), (-0.4, -2.6), (0.4, -8.4)):
            bolt(part, (x_value, (0.4 + 1.7 + 0.04) * sign, z_value), (0, sign, 0), 0.15, 0.12)
        return part

    def shin(sign):
        part = Part()
        # кожухи оси колена с обеих сторон, болты (ось r 1.9)
        for end in (1, -1):
            lathe(part, 'metal', (0, 2.1 * end, 0), (0, end, 0), [(0.0, 1.75), (0.18, 1.75), (0.28, 1.45), (0.36, 0.8), (0.4, 0.0)], 20)
            for index in range(6):
                angle = 2 * math.pi * index / 6
                bolt(part, (1.25 * math.cos(angle), 2.33 * end, 1.25 * math.sin(angle)), (0, end, 0), 0.12, 0.09)
        for z_value in (-3.4, -6.0, -8.4):
            bolt(part, (2.45, 1.69, z_value), (0, 1, 0), 0.12, 0.09)
            bolt(part, (2.45, -1.69, z_value), (0, -1, 0), 0.12, 0.09)
        return part

    def foot(sign):
        part = Part()
        box(part, 'dark', (-5.3, 0, -2.5), (1.2, 1.6, 1.0), bevel=0.2)       # отбойник на конце пятки
        for end in (1, -1):
            lathe(part, 'metal', (0, 2.2 * end, 0), (0, end, 0), [(0.0, 1.7), (0.18, 1.7), (0.28, 1.3), (0.34, 0.0)], 16)
            for index in range(5):
                angle = 2 * math.pi * index / 5
                bolt(part, (1.2 * math.cos(angle), 2.45 * end, 1.2 * math.sin(angle)), (0, end, 0), 0.11, 0.09)
        for y_value in (-1.6, 1.6):
            bolt(part, (2.6, y_value, 0.0), (0, 0, 1), 0.15, 0.12)
        return part

    return {'body': body, 'head': head}, thigh, shin, foot


# ================================================================ STRIZH

def strizh():
    """лёгкий разведчик: клиновидный корпус, длинные ноги коленом назад, трёхпалые ступни;
    слот 1 (средний) на пилоне справа, слот 2 (лёгкий) слева."""

    # пропорции (29.11.2026): ноги были втрое выше корпуса ("цыплёнок") - бедро 18 -> 12.5,
    # голень 17 -> 12 (по длине x0.7), толщина ног x1.1, корпус x1.2 (body_scale)
    kt, ks, wide = STRIZH_THIGH / 18.0, STRIZH_SHIN / 17.0, STRIZH_LEG_WIDTH

    def thigh(sign):
        part = Part()
        if STRIZH_DETAILS:
            # 29.11.2026: шарнир меньше (ось r 2.0 вместо 3.4), бедро тоньше (3.4 вместо 4.6) и
            # фигурное: верх обходит ось дугой, спереди выпуклое, сзади над коленом вырез
            cylinder(part, 'metal', (0, -1.8 * sign, 0), (0, 2.5 * sign, 0), 2.0, 16)
            cylinder(part, 'dark', (0, -2.4 * sign, 0), (0, -1.8 * sign, 0), 1.3, 12)
            outline_plate(part, 'paint', STRIZH_THIGH_OUTLINE, *sorted((0.4 * sign - 1.7, 0.4 * sign + 1.7)), bevel=0.4)
            box(part, 'accent', (2.75, 0.4 * sign, -4.6), (0.7, 2.6, 4.2), bevel=0.25)
        else:
            cylinder(part, 'metal', (0, -3.4 * sign, 0), (0, 3.6 * sign, 0), 3.4, 12)
            cylinder(part, 'dark', (0, -4.2 * sign, 0), (0, -3.4 * sign, 0), 2.2, 10)
            box(part, 'paint', (0.6 * wide, 0.4 * sign, -8.5 * kt), (6.5 * wide, 4.2 * wide, 15 * kt), bevel=1.0, taper=(1.25, 1.1))
            box(part, 'accent', (2.7 * wide, 0.4 * sign, -6 * kt), (1.4, 3.4 * wide, 8 * kt), bevel=0.4)
            box(part, 'dark', (-2.6 * wide, 0.4 * sign, -9 * kt), (1.6, 3.0 * wide, 10 * kt), bevel=0.3)
            cylinder(part, 'metal', (-2.4, 0.4 * sign, -3), (-3.0, 0.4 * sign, -14), 0.8, 8)   # гидроцилиндр
        return part

    def shin(sign):
        part = Part()
        if STRIZH_DETAILS:
            # ось колена r 1.9 (было 2.6), стойка голени фигурная с вырезом сзади, спереди
            # отдельная изогнутая бронепластина
            cylinder(part, 'metal', (0, -2.1, 0), (0, 2.1, 0), 1.9, 16)
            outline_plate(part, 'metal', STRIZH_SHIN_OUTLINE, -1.35, 1.35, bevel=0.3)
            outline_plate(part, 'paint', STRIZH_SHIN_PLATE, -1.65, 1.65, bevel=0.3)
            box(part, 'accent', (2.45, 0, -8.6), (0.6, 2.6, 1.6), bevel=0.2)
            # кронштейн пальцев гидроцилиндров голеностопа на задней грани у колена
            box(part, 'dark', (-2.3, 0, STRIZH_ANKLE_PIN[2]), (1.4, 3.4, 1.8), bevel=0.3)
            for cheek in (-1.4, 0.0, 1.4):
                box(part, 'metal', (STRIZH_ANKLE_PIN[0], cheek, STRIZH_ANKLE_PIN[2]), (1.3, 0.3, 1.5), bevel=0.1)
        else:
            cylinder(part, 'metal', (0, -2.8, 0), (0, 2.8, 0), 2.6, 10)
            box(part, 'metal', (0, 0, -8.5 * ks), (3.2 * wide, 2.8 * wide, 16 * ks), bevel=0.6, taper=(0.85, 0.9))
            hull(part, 'paint', [(x * wide, y * wide, z * ks) for x, y, z in
                                 [(1.4, -2.0, -1.5), (1.4, 2.0, -1.5), (3.2, -1.8, -6), (3.2, 1.8, -6),
                                  (2.4, -1.6, -14), (2.4, 1.6, -14), (1.0, -1.7, -13), (1.0, 1.7, -13),
                                  (0.6, -1.9, -2), (0.6, 1.9, -2)]])
            box(part, 'accent', (2.6 * wide, 0, -9.5 * ks), (1.0, 2.8 * wide, 2.2), bevel=0.3)
            cylinder(part, 'dark', (-2.0, 0, -2), (-1.6, 0, -13.5), 0.6, 6)
            cylinder(part, 'metal', (-2.0, 0, -6), (-1.8, 0, -11), 0.95, 8)
        return part

    def foot(sign):
        part = Part()
        cylinder(part, 'metal', (0, -2.2, 0), (0, 2.2, 0), 2.0, 10)
        box(part, 'dark', (0.5, 0, -1.3), (5, 4.6, 2.6), bevel=0.6)
        # три пальца: средний вперёд, боковые разведены; пятка назад. 30.11.2026: концы пальцев
        # и пятки тупые (были острые, как когти и шпора)
        for angle, length in ((0.0, 9.5), (0.45, 7.5), (-0.45, 7.5)):
            direction = np.array([math.cos(angle), math.sin(angle), 0])
            across = np.array([-direction[1], direction[0], 0])
            base = np.array([2.0, 0, -1.6])
            tip = base + direction * length
            points = []
            for along, half, top in ((0, 1.3, 1.0), (0.7, 1.05, 0.6), (1.0, 0.85, 0.1)):
                center = base + (tip - base) * along
                for s in (-1, 1):
                    points.append(tuple(center + across * half * s + np.array([0, 0, top])))
                    points.append(tuple(center + across * half * s + np.array([0, 0, -1.5])))
            hull(part, 'metal' if angle == 0 else 'paint', points)
        hull(part, 'metal', [(-1, -0.9, -0.4), (-1, 0.9, -0.4), (-1, -0.9, -2.9), (-1, 0.9, -2.9),
                             (-4.6, -0.75, -2.9), (-4.6, 0.75, -2.9), (-4.6, -0.75, -1.9), (-4.6, 0.75, -1.9)])
        if STRIZH_DETAILS:
            # проушина штока гидроцилиндра на пятке
            box(part, 'dark', (-3.1, 0, -1.2), (1.4, 3.2, 1.0), bevel=0.25)
            for cheek in (-1.35, 0.0, 1.35):
                box(part, 'metal', (STRIZH_ANKLE_EYE[0], cheek, STRIZH_ANKLE_EYE[2] - 0.15), (1.1, 0.28, 1.3), bevel=0.1)
        return part

    pelvis = Part()
    box(pelvis, 'metal', (0, 0, 0), (9, 13, 5.5), bevel=1.2, taper=(0.9, 0.9))
    box(pelvis, 'dark', (0, 0, 3.4), (7, 8, 1.6), bevel=0.4)
    cylinder(pelvis, 'dark', (0, 0, 2), (0, 0, 4.5), 3.2, 12)
    box(pelvis, 'paint', (3.6, 0, -0.5), (2.5, 10, 4), bevel=0.8)
    # torso_z 1.0 (29.11.2026, было 4.0): низ корпуса (z 1.4..2.5 над tag_torso) висел над тазом и
    # цилиндрами бёдер (верх 4.5 и 3.4 над тазом) с просветом 2..3 - в ангаре спереди корпус не
    # соединялся с ногами. Теперь кольцо таза входит в днище, корпус лежит на цилиндрах бёдер.
    # hip_z -4.9 (было 2): с короткими ногами таз ниже, колено согнуто как прежде (высота
    # таза над лодыжкой - 0.65 длины ноги)
    spec = dict(hip_z=-4.9, hip_y=8.5, torso_z=1.0, thigh=STRIZH_THIGH, shin=STRIZH_SHIN, ankle_height=3.2, knee_forward=False,
                lift=5.0, bob=0.9, sway=0.03, crouch=3.5, body_scale=STRIZH_BODY_SCALE, stride_time=0.6,
                pelvis_part=pelvis, thigh_part=thigh, shin_part=shin, foot_part=foot)
    if STRIZH_DETAILS:
        detail_parts, spec['thigh_detail'], spec['shin_detail'], spec['foot_detail'] = strizh_details()
        spec['ankle_actuators'] = []
        for y_value in (-0.7, 0.7):
            pin = (STRIZH_ANKLE_PIN[0], y_value, STRIZH_ANKLE_PIN[2])
            eye = (STRIZH_ANKLE_EYE[0], y_value, STRIZH_ANKLE_EYE[2])
            barrel, rod, stroke = actuator_parts(pin, eye, (0, 0, -spec['shin']), distances=STRIZH_ANKLE_STROKE)
            spec['ankle_actuators'].append(dict(pin=pin, eye=eye, barrel=barrel, rod=rod))
        spec['actuator_stroke'] = STRIZH_ANKLE_STROKE

    upper_root = Node('upper_root')
    body = Part()
    # корпус-клин: широкая корма, нос сходится к кабине
    if STRIZH_DETAILS:
        # 29.11.2026: корпус короче спереди на 3 - в носу место для кабины (стёкла, кресло,
        # пульты - strizh_details); нос ниже пола кабины (z 8)
        box(body, 'paint', (-2.5, 0, 8), (17, 15, 11), bevel=2.0, taper=(0.82, 0.8), shift=(1.0, 0))
        hull(body, 'paint', [(5.5, -6, 3.5), (5.5, 6, 3.5), (5.5, -6, 8.0), (5.5, 6, 8.0),
                             (14, -3, 5.5), (14, 3, 5.5), (13.6, -3, 8.0), (13.6, 3, 8.0)])
    else:
        box(body, 'paint', (-1, 0, 8), (20, 15, 11), bevel=2.0, taper=(0.82, 0.8), shift=(1.0, 0))
        hull(body, 'paint', [(6, -6, 3.5), (6, 6, 3.5), (6, -5.5, 12.5), (6, 5.5, 12.5),
                             (14, -3, 5.5), (14, 3, 5.5), (13, -2.5, 10), (13, 2.5, 10)])
        hull(body, 'glass', [(7.5, -3.6, 12.3), (7.5, 3.6, 12.3), (12.6, -2.3, 10.2), (12.6, 2.3, 10.2),
                             (8.5, -3.2, 13.2), (8.5, 3.2, 13.2)])
    box(body, 'accent', (10.5, 0, 4.4), (5, 6.5, 1.6), bevel=0.4)
    box(body, 'dark', (0, 0, 2.6), (15, 10, 2.4), bevel=0.6)
    # боковые воздухозаборники с решётками
    for sign in (1, -1):
        hull(body, 'accent', side([(-3, -7.2, 5), (5, -6.5, 5.2), (-3, -7.2, 11), (4, -6.6, 10.5),
                                   (-2, -9.0, 6), (-2, -9.0, 10)], sign))
        for slat in range(4):
            box(body, 'dark', (-2.2 + slat * 1.1, sign * 8.6, 8), (0.5, 0.6, 3.4))
    # хребет, двигательный блок, сопла
    box(body, 'metal', (-4, 0, 14.0), (12, 3.6, 2.2), bevel=0.7)
    box(body, 'metal', (-11.5, 0, 8.5), (5, 11, 8.5), bevel=1.2)
    for sign in (1, -1):
        if STRIZH_DETAILS:
            continue                # сопла подробно - nozzle() в strizh_details
        cylinder(body, 'dark', (-13.5, sign * 3, 8), (-15.5, sign * 3, 8), 2.2, 12, radius_end=2.6)
        cylinder(body, 'glow', (-15.4, sign * 3, 8), (-15.6, sign * 3, 8), 1.7, 12)
    # кили и антенна
    for sign in (1, -1):
        hull(body, 'paint', side([(-12, -3.2, 13.5), (-6, -3.2, 13.5), (-12, -4.6, 20.5), (-10, -4.4, 20.5),
                                  (-12, -2.6, 13.5), (-6, -2.6, 13.5)], sign))
    cylinder(body, 'dark', (-7, 5.5, 14), (-7.5, 5.5, 27), 0.35, 5, caps=False)
    headlight(body, (-7.5, 5.5, 26.9), (0, 0, 1), 0.38)     # маячок на антенне (был светящийся кубик)
    # пилоны оружия: справа средний (слот 1), слева лёгкий (слот 2), над ними бронещитки
    box(body, 'metal', (1.5, -9.6, 8.5), (8, 3.4, 5), bevel=0.8)
    cylinder(body, 'dark', (1.5, -8, 8.5), (1.5, -12.6, 8.5), 2.2, 10)
    hull(body, 'paint', [(-3, -8.2, 11), (7, -8.2, 11), (-2, -12.4, 13), (5, -12.4, 13), (-3, -8.2, 13.6), (6, -8.2, 13.6)])
    box(body, 'metal', (1.5, 9.4, 8.5), (7, 3.0, 4.2), bevel=0.7)
    cylinder(body, 'dark', (1.5, 8, 8.5), (1.5, 11.8, 8.5), 1.9, 10)
    hull(body, 'paint', [(-2, 8.2, 11), (6, 8.2, 11), (-1, 11.6, 12.6), (4, 11.6, 12.6), (-2, 8.2, 13.2), (5, 8.2, 13.2)])
    body_node = Node('torso', (0, 0, 0), body, upper_root)
    if STRIZH_DETAILS:
        Node('detail_body', (0, 0, 0), detail_parts['body'], body_node)
    Node('tag_head', (4.5, 0, 14.4), None, body_node)
    Node('tag_weapon1', (1.5, -13.0, 8.5), None, body_node)
    Node('tag_weapon2', (1.5, 12.2, 8.5), None, body_node)
    Node('tag_weapon', (1.5, -13.0, 8.5), None, body_node)
    Node('tag_torso', (0, 0, 0), None, upper_root)

    head_root = Node('head_root')
    head = Part()
    hull(head, 'paint', [(-3, -3.4, 0), (-3, 3.4, 0), (4, -2.6, 0.5), (4, 2.6, 0.5), (-2.5, -3, 4.2), (-2.5, 3, 4.2),
                         (2.5, -2.2, 4.0), (2.5, 2.2, 4.0), (5.2, -1.6, 2.2), (5.2, 1.6, 2.2)])
    hull(head, 'glass', [(4.1, -2.0, 1.4), (4.1, 2.0, 1.4), (5.25, -1.4, 2.0), (5.25, 1.4, 2.0), (3.6, -1.8, 3.4), (3.6, 1.8, 3.4)])
    led_strip(head, (5.12, 0, 2.2), (1, 0, 0), 2.1, 0.36, frame=0.08)   # 30.11.2026: была светящаяся полоса
    for sign in (1, -1):
        cylinder(head, 'dark', (1, sign * 3.2, 2.2), (1, sign * 4.4, 2.2), 1.2, 8)
        headlight(head, (1, sign * 4.35, 2.2), (0, sign, 0), 0.62)     # 30.11.2026: был светящийся диск
    head_node = Node('head', (0, 0, 0), head, head_root)
    if STRIZH_DETAILS:
        Node('detail_head', (0, 0, 0), detail_parts['head'], head_node)
    Node('tag_head', (0, 0, 0), None, head_root)
    palette = {'default': ((72, 74, 76), (236, 118, 30))}      # тёмно-серый с 29.11.2026 (был светло-серый)
    return 'strizh', spec, upper_root, body_node, head_root, palette


# ================================================================ MOLOT

def molot_details():
    """детали MOLOT (29.11.2026): кабина со стеклом по центру крыши, силовой блок на корме
    (радиатор, выхлопные трубы с кожухами, габариты, люк), накладная броня с болтами, следы
    попаданий на щите, погон оружия, проушины, скобы и поручень, ящик ЗИП, горловина топлива,
    фары, дымовые гранатомёты; голова - датчик с прожектором и антенной."""
    body = Part()
    # ---- кабина на крыше по центру: стенки, крыша, лобовое стекло со стойкой, боковые щели
    for sign in (1, -1):
        hull(body, 'paint', [(1.5, sign * 4.4, 18.0), (11.6, sign * 4.0, 18.0), (1.5, sign * 4.4, 22.8), (8.9, sign * 3.8, 22.6),
                             (1.5, sign * 3.7, 18.0), (11.2, sign * 3.4, 18.0), (1.5, sign * 3.7, 22.8), (8.7, sign * 3.2, 22.6)])
        hull(body, 'canopy', [(4.0, sign * 4.45, 20.4), (8.6, sign * 4.15, 20.4), (4.0, sign * 4.45, 21.6), (8.3, sign * 4.05, 21.5),
                              (4.0, sign * 4.3, 20.4), (8.6, sign * 4.0, 20.4), (4.0, sign * 4.3, 21.6), (8.3, sign * 3.9, 21.5)])
        box(body, 'dark', (6.3, sign * 4.55, 20.15), (5.0, 0.25, 0.2))                       # козырёк щели
    hull(body, 'paint', [(1.2, -4.5, 22.6), (1.2, 4.5, 22.6), (9.0, -3.9, 22.4), (9.0, 3.9, 22.4),
                         (1.2, -4.5, 23.4), (1.2, 4.5, 23.4), (8.6, -3.8, 23.2), (8.6, 3.8, 23.2)])      # крыша
    hull(body, 'paint', [(1.0, -4.4, 18.0), (1.0, 4.4, 18.0), (1.0, -4.4, 22.8), (1.0, 4.4, 22.8),
                         (1.7, -4.2, 18.0), (1.7, 4.2, 18.0), (1.7, -4.2, 22.8), (1.7, 4.2, 22.8)])      # задняя стенка
    windshield = [(8.85, -3.5, 22.5), (11.5, -3.7, 18.6), (11.5, 3.7, 18.6), (8.85, 3.5, 22.5)]
    hull(body, 'canopy', [tuple(point) for point in windshield] + [(x - 0.14, y, z - 0.04) for x, y, z in windshield])
    for first, second in ((windshield[0], windshield[1]), (windshield[3], windshield[2]), (windshield[0], windshield[3]),
                          (windshield[1], windshield[2])):
        cylinder(body, 'metal', first, second, 0.26, 8)
    cylinder(body, 'metal', (11.5, 0, 18.6), (8.85, 0, 22.5), 0.2, 8)                               # средняя стойка
    box(body, 'dark', (6.3, 0, 18.15), (9.6, 7.6, 0.3))                                               # пол
    # кресло, ручки, приборная доска с экранами, боковые пульты, потолочная панель
    box(body, 'dark', (4.6, 0, 18.85), (2.0, 1.8, 1.1), bevel=0.15)
    box(body, 'seat', (4.75, 0, 19.6), (2.1, 2.1, 0.45), bevel=0.15)
    hull(body, 'seat', [(3.4, -1.05, 19.7), (3.4, 1.05, 19.7), (3.0, -0.95, 22.3), (3.0, 0.95, 22.3),
                        (3.95, -1.05, 19.8), (3.95, 1.05, 19.8), (3.5, -0.95, 22.3), (3.5, 0.95, 22.3)])
    box(body, 'seat', (3.1, 0, 22.55), (0.55, 1.3, 0.7), bevel=0.15)
    for sign in (1, -1):
        box(body, 'dark', (5.0, sign * 1.45, 20.3), (1.9, 0.4, 0.3), bevel=0.08)
        cylinder(body, 'dark', (5.6, sign * 1.45, 20.45), (5.75, sign * 1.45, 21.2), 0.12, 8)
        box(body, 'blink_red' if sign > 0 else 'blink_green', (5.8, sign * 1.45, 21.3), (0.14, 0.14, 0.08))
        hull(body, 'accent', [(3.3, sign * 0.55, 22.2), (3.35, sign * 0.4, 22.2), (4.85, sign * 0.35, 19.85), (4.85, sign * 0.5, 19.85),
                              (3.4, sign * 0.55, 22.2), (4.95, sign * 0.45, 19.85)])
        box(body, 'dark', (6.6, sign * 3.2, 19.2), (3.6, 0.9, 1.4), bevel=0.12)
        for index in range(4):
            material = ('blink_amber', 'blink_blue', 'blink_green', 'blink_red')[(index + (sign > 0)) % 4]
            box(body, material, (5.6 + index * 0.65, sign * 2.85, 19.95), (0.18, 0.12, 0.08))
    hull(body, 'dark', [(8.0, -3.2, 18.3), (8.0, 3.2, 18.3), (8.7, -3.0, 20.0), (8.7, 3.0, 20.0),
                        (10.6, -3.4, 18.3), (10.6, 3.4, 18.3), (10.0, -3.2, 19.3), (10.0, 3.2, 19.3)])
    for sign in (1, -1):
        hull(body, 'screen', [(8.3, sign * 0.45, 19.0), (8.3, sign * 2.3, 19.0), (8.6, sign * 0.45, 19.75), (8.6, sign * 2.3, 19.75),
                              (8.36, sign * 0.45, 18.98), (8.36, sign * 2.3, 18.98), (8.66, sign * 0.45, 19.73), (8.66, sign * 2.3, 19.73)])
    for index, material in enumerate(('blink_green', 'blink_amber', 'blink_red', 'blink_blue', 'blink_green', 'blink_amber', 'blink_red')):
        box(body, material, (8.15, -1.5 + index * 0.5, 18.65), (0.1, 0.16, 0.12))
    box(body, 'dark', (5.5, 0, 22.45), (2.6, 2.8, 0.25), bevel=0.06)
    for index, material in enumerate(('blink_blue', 'blink_red', 'blink_amber')):
        box(body, material, (5.5 + (index - 1) * 0.6, 0.0, 22.3), (0.15, 0.15, 0.06))
    # ---- лобовая плита: накладные листы с болтами по обе стороны полосы, фары внизу
    for sign in (1, -1):
        corners = [(14.0, sign * 1.5, 13.6), (14.0, sign * 9.2, 13.6), (15.7, sign * 9.6, 9.6), (15.7, sign * 1.5, 9.6)]
        plate(body, 'paint', corners, 0.45, (0.85, 0, 0.53), 0.3)
        for y_value in (2.2, 5.2, 8.4):
            for x_value, z_value in ((14.35, 13.0), (15.6, 10.2)):
                bolt(body, (x_value + 0.38, sign * y_value, z_value + 0.24), (0.85, 0, 0.53), 0.2, 0.16)
        headlight(body, (15.3, sign * 7.0, 6.8), (1, 0, 0), 1.2)
        box(body, 'dark', (16.5, sign * 7.0, 8.35), (1.6, 2.5, 0.22))                      # козырёк фары
    # ---- наплечники: накладные листы спереди и снаружи, болты
    for sign in (1, -1):
        plate(body, 'paint', [(-6.0, sign * 20.3, 8.5), (6.0, sign * 20.3, 8.5), (5.6, sign * 20.0, 16.6), (-5.6, sign * 20.0, 16.6)],
              0.5, (0, sign, 0.05), 0.3) if sign < 0 else None
        for x_value in (-5.0, 0.0, 5.0):
            bolt(body, (x_value, sign * 15.0, 18.05), (0, 0, 1), 0.2, 0.15) if sign > 0 else None
    for x_value in (-4.6, 4.6):
        for z_value in (9.2, 15.8):
            bolt(body, (x_value, -20.85, z_value), (0, -1, 0), 0.2, 0.16)
    # ---- щит: второй слой и следы попаданий (вмятины с оплавленной кромкой)
    hull(body, 'paint', [(-3.5, 23.0, 5.0), (6.5, 23.0, 5.0), (-3.5, 23.0, 12.6), (5.5, 23.0, 12.0),
                         (-3.2, 23.6, 5.3), (6.2, 23.6, 5.3), (-3.2, 23.6, 12.3), (5.2, 23.6, 11.7)])
    for x_value, z_value, radius in ((-1.8, 11.0, 0.75), (3.8, 6.4, 0.95), (0.8, 8.0, 0.55), (6.8, 13.2, 0.6), (-4.6, 4.2, 0.7)):
        surface = 23.62 if (-3.2 <= x_value <= 6.0 and 5.3 <= z_value <= 12.0) else 23.02
        torus(body, 'metal', (x_value, surface, z_value), (0, 1, 0), radius, radius * 0.28, 14, 6)
        lathe(body, 'dark', (x_value, surface + 0.05, z_value), (0, -1, 0),
              [(0.0, radius * 0.85), (radius * 0.25, radius * 0.6), (radius * 0.4, 0.0)], 12, inward=True)
    for x_value in (-2.6, 1.6, 5.4):
        for z_value in (5.9, 11.6):
            bolt(body, (x_value, 23.65, z_value), (0, 1, 0), 0.18, 0.14)
    # ---- погон оружия: кольцо с болтами и зубчатый венец
    lathe(body, 'metal', (0, -16, 17.95), (0, 0, 1), [(0.0, 6.2), (0.5, 6.2), (0.7, 5.9), (0.7, 5.2)], 32, smooth=False)
    for index in range(16):
        angle = 2 * math.pi * index / 16
        bolt(body, (5.75 * math.cos(angle), -16 + 5.75 * math.sin(angle), 18.68), (0, 0, 1), 0.17, 0.14)
    for index in range(36):
        angle = 2 * math.pi * index / 36
        box(body, 'dark', (5.3 * math.cos(angle), -16 + 5.3 * math.sin(angle), 20.0), (0.35, 0.35, 0.9))
    # ---- корма: силовой блок - радиатор в раме, трубы с кожухами, габариты, люк
    hull(body, 'dark', [(-19.0, -8.6, 4.6), (-19.0, 8.6, 4.6), (-19.0, -8.6, 13.4), (-19.0, 8.6, 13.4),
                        (-19.6, -8.6, 4.6), (-19.6, 8.6, 4.6), (-19.6, -8.6, 13.4), (-19.6, 8.6, 13.4)])      # рама
    for index in range(10):
        z_value = 5.3 + index * 0.82
        hull(body, 'metal', [(-19.5, -7.9, z_value), (-19.5, 7.9, z_value), (-19.9, -7.9, z_value + 0.45),
                             (-19.9, 7.9, z_value + 0.45), (-19.4, -7.9, z_value + 0.12), (-19.4, 7.9, z_value + 0.12)])
    for y_value in (-2.65, 2.65):
        box(body, 'dark', (-19.75, y_value, 9.0), (0.5, 0.4, 8.6))                           # перегородки
    for sign in (1, -1):
        for z_value in (5.0, 13.0):
            bolt(body, (-19.65, sign * 8.1, z_value), (-1, 0, 0), 0.18, 0.14)
        # выхлопная труба: фланец, труба, кожух с прорезями и бандажами, срез - раскалённый
        base = (-16.5, sign * 6.5, 18.0)
        lathe(body, 'metal', base, (0, 0, 1), [(0.0, 3.0), (0.5, 3.0), (0.65, 2.5), (0.65, 2.1)], 20, smooth=False)
        for index in range(6):
            angle = 2 * math.pi * index / 6
            bolt(body, (base[0] + 2.65 * math.cos(angle), base[1] + 2.65 * math.sin(angle), 18.55), (0, 0, 1), 0.14, 0.12)
        cylinder(body, 'dark', (base[0], base[1], 18.6), (base[0], base[1], 26.0), 1.9, 18)
        lathe(body, 'dark', (base[0], base[1], 26.0), (0, 0, 1), [(0.0, 1.9), (0.3, 2.05), (0.3, 1.55), (-1.5, 1.55)], 18,
              smooth=False, inward=False)
        lathe(body, 'engine_glow', (base[0], base[1], 25.0), (0, 0, 1), [(1.3, 1.55), (0.0, 1.0)], 18, inward=True)
        for index in range(8):
            angle = 2 * math.pi * (index + 0.5) / 8
            start = np.array([base[0] + 2.35 * math.cos(angle), base[1] + 2.35 * math.sin(angle), 19.4])
            box(body, 'metal', tuple(start + np.array([0, 0, 2.6])), (0.55 if abs(math.cos(angle)) < 0.7 else 0.25,
                                                                        0.25 if abs(math.cos(angle)) < 0.7 else 0.55, 5.2))
        for z_value in (19.4, 22.0, 24.6):
            torus(body, 'metal', (base[0], base[1], z_value), (0, 0, 1), 2.35, 0.2, 20, 6)
        # габарит и задняя фара
        box(body, 'dark', (-19.2, sign * 9.0, 15.8), (0.7, 1.6, 1.0), bevel=0.15)
        # 30.11.2026: стекло lamp_tail с призмами (было: красная плашка под стеклом)
        led_strip(body, (-19.56, sign * 9.0, 15.8), (-1, 0, 0), 1.36, 0.76, rows=2, frame=0.06, material='lamp_tail')
    # люк обслуживания над радиатором: лист, петли, замок
    plate(body, 'paint', [(-19.05, -3.6, 14.0), (-19.05, 3.6, 14.0), (-18.95, 3.6, 17.4), (-18.95, -3.6, 17.4)], 0.25, (-1, 0, 0), 0.15)
    for y_value in (-2.4, 2.4):
        cylinder(body, 'metal', (-19.4, y_value - 0.6, 17.3), (-19.4, y_value + 0.6, 17.3), 0.22, 8)
    box(body, 'accent', (-19.35, 0, 14.5), (0.3, 1.2, 0.5), bevel=0.06)
    # ---- горловина топлива на корме справа сверху (жёлтая крышка), ящик ЗИП справа
    lathe(body, 'dark', (-13.5, -8.0, 18.0), (0, 0, 1), [(0.0, 1.0), (0.6, 1.0), (0.6, 1.2), (0.78, 1.2), (0.78, 0.0)], 16, smooth=False)
    lathe(body, 'accent', (-13.5, -8.0, 18.78), (0, 0, 1), [(0.0, 1.05), (0.25, 1.05), (0.33, 0.9), (0.33, 0.0)], 16, smooth=False)
    box(body, 'dark', (-13.5, -8.0, 19.2), (1.4, 0.25, 0.5))
    box(body, 'paint', (-15.5, -10.9, 9.0), (4.2, 1.6, 3.4), bevel=0.3)
    for x_value in (-16.8, -14.2):
        box(body, 'accent', (x_value, -11.75, 9.6), (0.55, 0.15, 1.0))
    # ---- проушины для крана на крыше, скобы и поручень на левом борту ранца
    for x_value, y_value in ((5.2, 8.6), (5.2, -8.6), (-10.4, 8.8), (-10.4, -8.8)):
        box(body, 'metal', (x_value, y_value, 18.15), (1.8, 1.3, 0.5), bevel=0.15)
        box(body, 'dark', (x_value, y_value, 18.5), (0.6, 0.5, 0.35), bevel=0.08)
        torus(body, 'metal', (x_value, y_value, 19.35), (0, 1, 0), 0.78, 0.25, 16, 8)
        for dx in (-0.65, 0.65):
            bolt(body, (x_value + dx, y_value, 18.42), (0, 0, 1), 0.13, 0.1)
    for index, z_value in enumerate((6.0, 9.0, 12.0, 15.0)):
        rung(body, 'accent', -16.0, 10.05, z_value, 1)
    cylinder(body, 'accent', (-11.0, 10.6, 19.6), (0.6, 10.6, 19.6), 0.24, 8)
    for x_value in (-11.0, -5.2, 0.6):
        cylinder(body, 'accent', (x_value, 10.5, 18.0), (x_value, 10.6, 19.6), 0.2, 8, caps=False)
    # ---- дымовые гранатомёты на наплечниках спереди: 2 x 3 трубки
    for sign in (1, -1):
        box(body, 'dark', (6.9, sign * 13.4, 18.4), (1.6, 4.2, 0.9), bevel=0.2)
        for y_value in (12.1, 13.4, 14.7):
            start = np.array([6.6, sign * y_value, 18.7])
            end = np.array([8.4, sign * y_value, 20.0])
            cylinder(body, 'dark', start, end, 0.5, 10, caps=False)
            lathe(body, 'dark', end, end - start, [(0.0, 0.5), (0.0, 0.33), (-0.3, 0.33), (-0.3, 0.0)], 10, smooth=False)
    # ---- болты по стыку корпуса и ранца
    for sign in (1, -1):
        for z_value in (6.0, 9.5, 13.0, 16.5):
            bolt(body, (-12.6, sign * 10.25, z_value), (0, sign, 0), 0.18, 0.14)

    head = Part()
    # датчик на крыше: короб на поворотной тумбе, объектив, прожектор на вилке, антенна
    cylinder(head, 'dark', (0, 0, 0), (0, 0, 0.8), 1.6, 16)
    box(head, 'paint', (0.2, 0, 1.9), (3.4, 2.6, 2.0), bevel=0.35)
    lathe(head, 'dark', (1.9, 0.5, 2.1), (1, 0, 0), [(0.0, 0.7), (0.4, 0.7), (0.4, 0.5)], 14, smooth=False)
    lathe(head, 'canopy', (2.3, 0.5, 2.1), (1, 0, 0), [(0.0, 0.5), (0.1, 0.35), (0.14, 0.0)], 14)
    led_strip(head, (1.92, -0.7, 2.5), (1, 0, 0), 0.6, 0.12, frame=0.04)
    for sign in (1, -1):
        hull(head, 'metal', [(-0.1, sign * 1.45, 2.4), (0.7, sign * 1.45, 2.4), (0.3, sign * 1.45, 3.6),
                             (-0.1, sign * 1.3, 2.4), (0.7, sign * 1.3, 2.4), (0.3, sign * 1.3, 3.6)])
    cylinder(head, 'metal', (0.3, -1.5, 3.3), (0.3, 1.5, 3.3), 0.14, 8)
    headlight(head, (-0.2, 0, 3.3), (1, 0, 0), 0.7)
    cylinder(head, 'dark', (-1.2, -0.9, 2.9), (-1.2, -0.9, 8.5), 0.12, 6, caps=False)
    headlight(head, (-1.2, -0.9, 8.45), (0, 0, 1), 0.16)    # маячок на антенне (был светящийся кубик)
    for x_value, y_value in ((-1.1, 1.0), (1.4, -1.0)):
        bolt(head, (x_value, y_value, 2.92), (0, 0, 1), 0.12, 0.1)
    return body, head


def molot_leg_details():
    """болты, колпаки осей, отбойники ступней MOLOT: функции (sign) -> Part."""
    def thigh_detail(sign):
        part = Part()
        lathe(part, 'metal', (0, -4.4 * sign, 0), (0, -sign, 0), [(0.0, 3.0), (0.25, 3.0), (0.42, 2.5), (0.55, 1.5), (0.6, 0.0)], 24)
        for index in range(10):
            angle = 2 * math.pi * index / 10
            bolt(part, (2.2 * math.cos(angle), -4.85 * sign, 2.2 * math.sin(angle)), (0, -sign, 0), 0.17, 0.13)
        face = (0.6 + 2.8 + 0.05) * sign
        for x_value, z_value in ((3.2, -3.0), (2.8, -11.0), (-3.2, -3.4), (-2.7, -10.6)):
            bolt(part, (x_value, face, z_value), (0, sign, 0), 0.2, 0.15)
        for z_value in (-4.0, -7.5, -11.0):
            bolt(part, (5.55, 0.6 * sign + 1.6, z_value), (1, 0, 0), 0.16, 0.12)
            bolt(part, (5.55, 0.6 * sign - 1.6, z_value), (1, 0, 0), 0.16, 0.12)
        # пальцы гидроцилиндров колена по обеим сторонам бедра: бобышка на грани, ось, шайба
        for side in (1, -1):
            face = 0.6 * sign + 2.8 * side
            reach = MOLOT_ACTUATOR_Y * side
            pin = (MOLOT_KNEE_PIN[0], 0, MOLOT_KNEE_PIN[2])
            cylinder(part, 'metal', (pin[0], face, pin[2]), (pin[0], face + 0.5 * side, pin[2]), 1.0, 14)
            cylinder(part, 'dark', (pin[0], face, pin[2]), (pin[0], reach + 0.9 * side, pin[2]), 0.45, 10)
            cylinder(part, 'metal', (pin[0], reach + 0.7 * side, pin[2]), (pin[0], reach + 0.9 * side, pin[2]), 0.8, 10)
        return part

    def shin_detail(sign):
        part = Part()
        for end in (1, -1):
            lathe(part, 'metal', (0, 3.4 * end, 0), (0, end, 0), [(0.0, 2.7), (0.22, 2.7), (0.36, 2.2), (0.48, 1.2), (0.52, 0.0)], 24)
            for index in range(8):
                angle = 2 * math.pi * index / 8
                bolt(part, (1.95 * math.cos(angle), 3.75 * end, 1.95 * math.sin(angle)), (0, end, 0), 0.15, 0.11)
        for z_value in (-6.0, -9.0, -12.0):
            bolt(part, (4.35, 2.95, z_value), (0, 1, 0), 0.15, 0.11)
            bolt(part, (4.35, -2.95, z_value), (0, -1, 0), 0.15, 0.11)
        # пальцы штоков цилиндров колена по бокам голени
        for side in (1, -1):
            eye = (MOLOT_KNEE_EYE[0], 0, MOLOT_KNEE_EYE[2])
            cylinder(part, 'metal', (eye[0], 2.5 * side, eye[2]), (eye[0], 3.0 * side, eye[2]), 0.9, 14)
            cylinder(part, 'dark', (eye[0], 2.5 * side, eye[2]), (eye[0], (MOLOT_ACTUATOR_Y + 0.85) * side, eye[2]), 0.42, 10)
            cylinder(part, 'metal', (eye[0], (MOLOT_ACTUATOR_Y + 0.66) * side, eye[2]), (eye[0], (MOLOT_ACTUATOR_Y + 0.85) * side, eye[2]),
                     0.75, 10)
        return part

    def foot_detail(sign):
        part = Part()
        box(part, 'dark', (6.8, 0, -1.6), (1.4, 8.6, 1.6), bevel=0.3)            # отбойник носка
        box(part, 'dark', (-4.6, 0, -1.4), (1.2, 7.4, 1.4), bevel=0.3)           # отбойник пятки
        for y_value in (-3.4, -1.1, 1.1, 3.4):
            bolt(part, (7.55, y_value, -1.6), (1, 0, 0), 0.15, 0.12)
        for end in (1, -1):
            lathe(part, 'metal', (0, 3.25 * end, 0), (0, end, 0), [(0.0, 2.3), (0.2, 2.3), (0.32, 1.8), (0.4, 0.0)], 20)
        for x_value in (-2.5, 4.0):
            for y_value in (-3.6, 3.6):
                bolt(part, (x_value, y_value, 0.05), (0, 0, 1), 0.18, 0.14)
        return part

    return thigh_detail, shin_detail, foot_detail


def molot_actuators(spec):
    """гидроцилиндры ног MOLOT: пара на колено по бокам ноги (корпус на бедре, шток на голени)."""
    actuators = []
    for joint, pin, eye, stroke, offset in (('knee', MOLOT_KNEE_PIN, MOLOT_KNEE_EYE, MOLOT_KNEE_STROKE, (0, 0, -spec['thigh'])),):
        for y_value in (-MOLOT_ACTUATOR_Y, MOLOT_ACTUATOR_Y):
            pin_point = (pin[0], y_value, pin[2])
            eye_point = (eye[0], y_value, eye[2])
            barrel, rod, _ = actuator_parts(pin_point, eye_point, offset, distances=stroke, thickness=MOLOT_ACTUATOR_THICKNESS)
            actuators.append(dict(joint=joint, pin=pin_point, eye=eye_point, barrel=barrel, rod=rod, stroke=stroke))
    return actuators


def molot():
    """тяжёлый штурмовик: широкий корпус со слоями брони, наплечники, короткие толстые ноги
    коленом вперёд, широкие ступни; тяжёлый слот на правом плече.
    29.11.2026 (MOLOT_DETAILS): проработка как у STRIZH - фигурные ноги с гидроцилиндрами,
    кабина со стеклом по центру крыши, силовой блок на корме, многослойная броня, детали
    с назначением (molot_details)."""

    def thigh(sign):
        part = Part()
        if MOLOT_DETAILS:
            # ось бедра r 3.4 (было 5), бедро - плита по контуру толщиной 5.6
            cylinder(part, 'metal', (0, -3.6 * sign, 0), (0, 4.2 * sign, 0), 3.4, 18)
            cylinder(part, 'dark', (0, -4.4 * sign, 0), (0, -3.6 * sign, 0), 2.4, 14)
            outline_plate(part, 'paint', MOLOT_THIGH_OUTLINE, *sorted((0.6 * sign - 2.8, 0.6 * sign + 2.8)), bevel=0.6)
            outline_plate(part, 'paint', MOLOT_THIGH_PLATE, *sorted((0.6 * sign - 2.2, 0.6 * sign + 2.2)), bevel=0.4)
            box(part, 'accent', (4.95, 0.6 * sign, -7.0), (0.6, 3.6, 4.8), bevel=0.2)
            return part
        cylinder(part, 'metal', (0, -4.8 * sign, 0), (0, 5.2 * sign, 0), 5.0, 14)
        cylinder(part, 'dark', (0, -5.8 * sign, 0), (0, -4.8 * sign, 0), 3.2, 12)
        box(part, 'paint', (0, 0.6 * sign, -7.2), (10, 8, 13), bevel=1.6, taper=(0.9, 0.95))
        box(part, 'accent', (4.6, 0.6 * sign, -6.5), (1.4, 6, 7), bevel=0.4)
        box(part, 'dark', (-4.4, 0.6 * sign, -7), (2, 6.4, 9), bevel=0.4)
        return part

    def shin(sign):
        part = Part()
        if MOLOT_DETAILS:
            # ось колена r 3.0 (было 4.2), стойка по контуру, наколенник и изогнутая
            # бронепластина спереди (колено вперёд - перед голени принимает удары)
            cylinder(part, 'metal', (0, -3.3, 0), (0, 3.3, 0), 3.0, 18)
            outline_plate(part, 'metal', MOLOT_SHIN_OUTLINE, -2.5, 2.5, bevel=0.45)
            outline_plate(part, 'paint', MOLOT_KNEE_CAP, -3.4, 3.4, bevel=0.5)
            outline_plate(part, 'paint', MOLOT_SHIN_PLATE, -3.0, 3.0, bevel=0.45)
            box(part, 'accent', (4.55, 0, -9.6), (0.6, 4.2, 1.5), bevel=0.2)
            return part
        cylinder(part, 'metal', (0, -4.2, 0), (0, 4.2, 0), 4.2, 12)
        # наколенник
        hull(part, 'paint', [(3, -4.4, 3), (3, 4.4, 3), (6.2, -3.8, 0), (6.2, 3.8, 0), (5.2, -3.6, -5), (5.2, 3.6, -5),
                             (1, -4.2, -3), (1, 4.2, -3)])
        box(part, 'metal', (0.4, 0, -8), (8, 7.4, 13), bevel=1.2, taper=(0.85, 0.85))
        hull(part, 'paint', [(4.0, -3.4, -4), (4.0, 3.4, -4), (5.0, -3.0, -12.5), (5.0, 3.0, -12.5),
                             (3.0, -3.4, -13.5), (3.0, 3.4, -13.5), (3.0, -3.6, -4.5), (3.0, 3.6, -4.5)])
        box(part, 'accent', (4.9, 0, -9), (0.8, 4.5, 1.6), bevel=0.2)
        for offset in (-1, 1):
            cylinder(part, 'dark', (-3.6, offset * 2.5, -2), (-3.4, offset * 2.5, -13), 0.9, 8)
        return part

    def foot(sign):
        part = Part()
        cylinder(part, 'metal', (0, -3.2, 0), (0, 3.2, 0), 2.6 if MOLOT_DETAILS else 3.0, 14)
        box(part, 'metal', (1.0, 0, -1.8), (10, 10, 3.6), bevel=1.0, taper=(0.85, 0.9))
        # четыре пальца: два вперёд, два назад
        for direction, offset in ((1, -2.8), (1, 2.8), (-1, -2.6), (-1, 2.6)):
            start_x = 5.5 if direction > 0 else -3.5
            tip_x = start_x + direction * 6.0
            hull(part, 'paint' if direction > 0 else 'dark',
                 [(start_x, offset - 1.9, -0.6), (start_x, offset + 1.9, -0.6), (start_x, offset - 1.9, -3.6), (start_x, offset + 1.9, -3.6),
                  (tip_x, offset - 1.2, -2.2), (tip_x, offset + 1.2, -2.2), (tip_x, offset - 1.4, -3.6), (tip_x, offset + 1.4, -3.6)])
        return part

    pelvis = Part()
    box(pelvis, 'metal', (0, 0, 0), (13, 21, 7), bevel=1.6, taper=(0.9, 0.95))
    box(pelvis, 'dark', (0, 0, 4.2), (9, 12, 2), bevel=0.5)
    cylinder(pelvis, 'dark', (0, 0, 3), (0, 0, 6), 5, 14)
    for sign in (1, -1):
        box(pelvis, 'paint', (5.5, sign * 6, -2), (3, 8, 7), bevel=0.8, taper=(0.8, 1))
    # stride_time 0.6 (29.11.2026): с прежним шагом колено в ходьбе выпрямлялось до 26
    # градусов и в присяде до 3 - нога вытягивалась в струну; цикл короче и чаще.
    # hip_z 2 (было -4): таз стоял на 20 над землёй при ногах 15 + 15, в каждом шаге бедро
    # повисало вертикально и колено (ось) опускалось до 3.4 над землёй - наколенник ложился
    # на землю; теперь не ниже 9.5, корпус выше на 6 (slotOffset в bg_robots.c)
    spec = dict(hip_z=2.0 if MOLOT_DETAILS else -4.0, hip_y=13.0, torso_z=5.0, thigh=15.0, shin=15.0, ankle_height=3.6,
                knee_forward=True, lift=5.0, bob=1.6, sway=0.045, crouch=4.0, stride_time=0.6 if MOLOT_DETAILS else 1.0,
                pelvis_part=pelvis, thigh_part=thigh, shin_part=shin, foot_part=foot)

    upper_root = Node('upper_root')
    body = Part()
    box(body, 'paint', (-1, 0, 10), (24, 26, 16), bevel=2.6, taper=(0.88, 0.86))
    # лобовая плита и слои брони
    hull(body, 'paint', [(10, -12, 3), (10, 12, 3), (16, -10.5, 6), (16, 10.5, 6), (13.5, -10, 15), (13.5, 10, 15),
                         (10, -11, 17), (10, 11, 17)])
    box(body, 'accent', (15.4, 0, 8.2), (1.4, 18, 1.8), bevel=0.4)
    if not MOLOT_DETAILS:
        hull(body, 'glass', [(13.7, -6, 12.6), (13.7, 6, 12.6), (14.6, -5.5, 11.6), (14.6, 5.5, 11.6), (13.2, -5.6, 13.6), (13.2, 5.6, 13.6)])
    box(body, 'dark', (0, 0, 2.4), (18, 18, 3.4), bevel=0.8)
    for layer in range(3):
        if MOLOT_DETAILS and layer == 0:
            continue                    # на месте первого слоя - кабина (molot_details)
        box(body, 'paint', (2 - layer * 6, 0, 18.4), (5.5, 18 - layer * 2, 1.6), bevel=0.5)
    # наплечники
    for sign in (1, -1):
        box(body, 'paint', (0, sign * 16.5, 12.5), (17, 7.5, 11), bevel=2.0, taper=(0.9, 0.85))
        box(body, 'accent', (8.2, sign * 16.5, 12.5), (1.4, 6.8, 9), bevel=0.4)
        box(body, 'dark', (0, sign * 20.3, 11), (12, 0.8, 6), bevel=0.2)
    # левый щит (у MOLOT нет левого оружия)
    hull(body, 'paint', [(-6, 20.6, 2), (10, 20.6, 2), (-6, 20.6, 17), (8, 20.6, 15),
                         (-5, 23.0, 3), (9, 23.0, 3), (-5, 23.0, 15.5), (7, 23.0, 14)])
    box(body, 'accent', (2, 23.1, 9), (12, 0.4, 2), bevel=0.1)
    # тяжёлый слот: поворотное основание на правом плече
    cylinder(body, 'metal', (0, -16, 18), (0, -16, 20.5), 5.2, 24 if MOLOT_DETAILS else 16)
    cylinder(body, 'dark', (0, -16, 20.5), (0, -16, 21.5), 4.2, 24 if MOLOT_DETAILS else 16)
    # ранец, выхлопные трубы, решётки
    box(body, 'paint' if MOLOT_DETAILS else 'metal', (-15, 0, 11), (8, 20, 14), bevel=1.5)
    if not MOLOT_DETAILS:
        for sign in (1, -1):
            cylinder(body, 'dark', (-17.5, sign * 6, 14), (-17.5, sign * 6, 25), 2.2, 12)
            cylinder(body, 'glow', (-17.5, sign * 6, 25), (-17.5, sign * 6, 25.3), 1.6, 12)
        for vent in range(5):
            box(body, 'dark', (-19.1, -7 + vent * 3.5, 9), (0.6, 2.2, 7))
    head_position = (6, 5, 18.5)
    head = Part()
    if MOLOT_DETAILS:
        details, head = molot_details()
        body.merge(details)
        head_position = MOLOT_HEAD_TAG
    body_node = Node('torso', (0, 0, 0), body, upper_root)
    Node('tag_head', head_position, None, body_node)
    Node('tag_weapon1', (0, -16, 21.5), None, body_node)
    Node('tag_weapon', (0, -16, 21.5), None, body_node)
    Node('tag_torso', (0, 0, 0), None, upper_root)

    head_root = Node('head_root')
    if not MOLOT_DETAILS:
        box(head, 'paint', (0, 0, 2.4), (9, 8, 4.8), bevel=1.2, taper=(0.85, 0.85))
        hull(head, 'glass', [(4.4, -3, 2.2), (4.4, 3, 2.2), (4.9, -2.6, 3.0), (4.9, 2.6, 3.0), (4.3, -2.8, 3.6), (4.3, 2.8, 3.6)])
        box(head, 'glow', (4.9, 0, 2.9), (0.3, 3.4, 0.5))
        cylinder(head, 'dark', (-2, -2.5, 4.8), (-2, -2.5, 9), 0.3, 5, caps=False)
    Node('head', (0, 0, 0), head, head_root)
    Node('tag_head', (0, 0, 0), None, head_root)
    if MOLOT_DETAILS:
        spec['thigh_detail'], spec['shin_detail'], spec['foot_detail'] = molot_leg_details()
        spec['joint_actuators'] = molot_actuators(spec)
    palette = {'default': ((96, 104, 74), (214, 172, 58))}
    return 'molot', spec, upper_root, body_node, head_root, palette


# ================================================================ оружие

# WALKER 30.11.2026: у оружия острых краёв нет - у каждого короба фаска (не меньше
# WEAPON_BEVEL_SHARE его наименьшего размера, до WEAPON_BEVEL_MAX), у цилиндров фаска на
# торцах и не меньше WEAPON_MIN_SIDES граней (гладкий блик вдоль ствола, как у штока).
# Стволы - материал 'barrel': свой шейдер с бликом, зависящим от взгляда (bake_weapons.py)
WEAPON_BEVEL_SHARE = 0.14
WEAPON_BEVEL_MAX = 0.14
WEAPON_MIN_SIDES = 24


def wbox(part, material, center, size, bevel=0.0, taper=(1.0, 1.0), shift=(0.0, 0.0)):
    """короб оружия: фаска на всех рёбрах."""
    bevel = max(bevel, min(WEAPON_BEVEL_MAX, min(size) * WEAPON_BEVEL_SHARE))
    box(part, material, center, size, bevel, taper, shift)


def disc(part, material, center, axis, side_u, side_v, radius, sides, sign):
    ring = [center + (side_u * math.cos(2 * math.pi * k / sides) + side_v * math.sin(2 * math.pi * k / sides)) * radius
            for k in range(sides)]
    cap_normal = axis * sign
    cap_faces = [(0, k, k + 1) for k in range(1, sides - 1)]
    ring_points = np.asarray(ring)
    normal = np.cross(ring_points[1] - ring_points[0], ring_points[2] - ring_points[0])
    if np.dot(normal, cap_normal) < 0:
        cap_faces = [(face[0], face[2], face[1]) for face in cap_faces]
    part.add(material, ring, [cap_normal] * sides, planar_uv(ring, cap_normal), cap_faces)


def wcyl(part, material, start, end, radius, sides=10, radius_end=None, caps=True):
    """цилиндр оружия: не меньше WEAPON_MIN_SIDES граней (тонкие - не меньше 12), на торцах
    фаска - конус шириной до WEAPON_BEVEL_MAX, крышка торца меньше на ширину фаски."""
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    radius_end = radius if radius_end is None else radius_end
    sides = max(sides, WEAPON_MIN_SIDES if min(radius, radius_end) >= 0.25 else 12)
    axis = end - start
    length = np.linalg.norm(axis)
    axis = axis / length
    chamfer = min(WEAPON_BEVEL_MAX, min(radius, radius_end) * 0.2, length * 0.2) if caps else 0.0
    if chamfer < 0.02:
        cylinder(part, material, start, end, radius, sides, radius_end, caps)
        return
    helper = np.array([0, 0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0, 0])
    side_u = np.cross(axis, helper); side_u /= np.linalg.norm(side_u)
    side_v = np.cross(axis, side_u)
    inner_start, inner_end = start + axis * chamfer, end - axis * chamfer
    ratio = chamfer / length
    mid_start = radius + (radius_end - radius) * ratio
    mid_end = radius_end + (radius - radius_end) * ratio
    cylinder(part, material, inner_start, inner_end, mid_start, sides, mid_end, caps=False)
    cylinder(part, material, start, inner_start, mid_start - chamfer, sides, mid_start, caps=False)
    cylinder(part, material, inner_end, end, mid_end, sides, mid_end - chamfer, caps=False)
    disc(part, material, start, axis, side_u, side_v, mid_start - chamfer, sides, -1)
    disc(part, material, end, axis, side_u, side_v, mid_end - chamfer, sides, 1)


# 30.11.2026: глубина канала ствола в калибрах (диаметрах): дно не видно ни под каким углом,
# кроме взгляда точно вдоль оси, а стенки канала тёмные
BORE_DEPTH = 8


def tube_ring(part, material, start, axis, length, outer, inner, sides=None):
    """кольцо (30.11.2026): обойма или хомут вокруг ствола без сплошного торца"""
    lathe(part, material, np.asarray(start, dtype=float), np.asarray(axis, dtype=float),
          [(0.0, inner), (0.0, outer), (length, outer), (length, inner), (0.0, inner)],
          sides or WEAPON_MIN_SIDES, smooth=False)


def hollow_muzzle(part, material, start, axis, length, outer, bore, depth):
    """пламегаситель с открытым каналом (30.11.2026): снаружи цилиндр с фаской на торце, в торце
    отверстие радиуса bore, стенка канала уходит внутрь на depth, дно канала тёмное (материал
    'bore', 05.12.2026: без освещения, темнеет вглубь - bake_weapons.py). До этого
    торец был сплошным, а канал - тёмной шайбой поверх (выглядело как заглушка)."""
    start, axis = np.asarray(start, dtype=float), np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    chamfer = min(WEAPON_BEVEL_MAX, outer * 0.2, (outer - bore) * 0.4)
    lip = min(0.04, (outer - bore) * 0.2)
    lathe(part, material, start, axis, [(0.0, bore), (0.0, outer), (length - chamfer, outer), (length, outer - chamfer),
                                        (length, bore + lip), (length - lip, bore), (length - 0.12, bore)],
          WEAPON_MIN_SIDES, smooth=False)
    lathe(part, 'bore', start, axis, [(length - 0.12, bore), (length - depth, bore), (length - depth, 0.0)],
          WEAPON_MIN_SIDES, smooth=False)


def rounded_rect_ring(half_y, half_z, radius, count=48):
    """точки скруглённого прямоугольника в плоскости (y, z) по лучам из центра через равные углы
    (count штук, против часовой стрелки): круглое отверстие с теми же углами получается ровным,
    а кольца соединяются без перекрута."""
    radius = max(min(radius, half_y - 1e-3, half_z - 1e-3), 1e-3)
    inner_y, inner_z = half_y - radius, half_z - radius

    def outside(point_y, point_z):
        over_y, over_z = abs(point_y) - inner_y, abs(point_z) - inner_z
        return np.hypot(max(over_y, 0.0), max(over_z, 0.0)) + min(max(over_y, over_z), 0.0) - radius > 0

    points = []
    for index in range(count):
        angle = 2 * np.pi * index / count
        dir_y, dir_z = np.cos(angle), np.sin(angle)
        near, far = 0.0, half_y + half_z
        for _ in range(40):
            middle = (near + far) / 2
            if outside(dir_y * middle, dir_z * middle):
                far = middle
            else:
                near = middle
        points.append((dir_y * near, dir_z * near))
    return points


def muzzle_brake(part, material, centre, size, bore, depth, bevel, count=48):
    """дульный тормоз-короб с отверстием канала (30.11.2026): скруглённый короб centre/size
    (вдоль +X), фаски по переднему и заднему краю, в переднем торце круглый канал радиуса bore
    глубиной depth (первые 0,15 - металл, дальше 'bore', дно тёмное). Раньше короб был сплошным.
    Дно канала должно быть ближе к дулу, чем торцы деталей позади (казённик): они пересекли бы
    канал и были бы видны в нём освещёнными."""
    cx, cy, cz = centre
    length, width, height = size
    front, back = cx + length / 2, cx - length / 2
    half_y, half_z = width / 2, height / 2
    outer = rounded_rect_ring(half_y, half_z, bevel * 1.2, count)
    inner = rounded_rect_ring(half_y - bevel, half_z - bevel, bevel * 0.4, count)
    count = len(outer)
    lip = min(0.06, bore * 0.1)

    def circle(radius):
        # окружность с теми же углами, что у точек прямоугольника: кольца соединяются без перекрута
        return [(radius * np.cos(np.arctan2(z, y)), radius * np.sin(np.arctan2(z, y))) for y, z in outer]

    def ring(points_2d, along):
        return [np.array([along, cy + y, cz + z]) for y, z in points_2d]

    def connect(material_name, first, second, axial_hint):
        positions, normals, uvs, faces = [], [], [], []
        for index in range(count):
            nxt = (index + 1) % count
            quad = [first[index], first[nxt], second[nxt], second[index]]
            normal = np.cross(quad[1] - quad[0], quad[3] - quad[0])
            if np.linalg.norm(normal) < 1e-9:
                normal = np.cross(quad[2] - quad[1], quad[3] - quad[1])
            if np.linalg.norm(normal) < 1e-9:
                continue
            normal = normal / np.linalg.norm(normal)
            middle = np.mean(quad, axis=0)
            radial = middle - np.array([middle[0], cy, cz])
            radial = radial / max(np.linalg.norm(radial), 1e-9)
            hint = np.array([axial_hint[0], 0, 0]) + radial * axial_hint[1]
            order = (0, 1, 2, 3)
            if np.dot(normal, hint) < 0:
                normal, order = -normal, (0, 3, 2, 1)
            base = len(positions)
            for corner in order:
                point = quad[corner]
                positions.append(point)
                normals.append(normal)
                uvs.append(planar_uv([point], normal, 1 / 8.0)[0])
            faces += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
        if faces:
            part.add(material_name, positions, normals, uvs, faces)

    back_inner, back_outer = ring(inner, back), ring(outer, back + bevel)
    front_outer, front_inner = ring(outer, front - bevel), ring(inner, front)
    # задний торец (в стволе) - кольцо вокруг канала (05.12.2026): сплошной торец перекрывал канал
    # на глубине короба, и в отверстии было видно освещённый металл
    connect(material, ring(circle(bore), back), back_inner, (-1, 0))
    connect(material, back_inner, back_outer, (-1, 1))                            # задняя фаска
    connect(material, back_outer, front_outer, (0, 1))                            # бока
    connect(material, front_outer, front_inner, (1, 1))                           # передняя фаска
    connect(material, front_inner, ring(circle(bore + lip), front), (1, 0))      # передний торец
    connect(material, ring(circle(bore + lip), front), ring(circle(bore), front - lip), (1, -1))
    connect(material, ring(circle(bore), front - lip), ring(circle(bore), front - 0.15), (0, -1))
    connect('bore', ring(circle(bore), front - 0.15), ring(circle(bore), front - depth), (0, -1))
    connect('bore', ring(circle(bore), front - depth), ring([(0.0, 0.0)] * count, front - depth), (1, 0))


def weapon_osa():
    """OSA, лёгкий пулемёт (29.11.2026): шестиствольный пулемёт Гатлинга по образцу
    пользователя. Неподвижная часть: двигатель сзади, короб затвора с крышкой и жёлтыми
    полосами, ручка для переноски с красным прицелом, подшипник блока стволов, патронный
    ящик справа и лента патронов из него в короб, опора снизу. Блок стволов (шесть стволов
    вокруг оси, два хомута, дульный блок, пламегасители) - отдельная модель osa_barrel.glb:
    cgame крутит её вокруг оси на теге tag_barrel, пока оружие стреляет (раскрутка и выбег,
    cg_weapons.c). Возвращает: часть, дуло, блок стволов, начало его оси."""
    part = Part()
    axis_z = 0.3
    # двигатель привода стволов сзади
    wcyl(part, 'dark', (-2.2, 0, axis_z), (0.3, 0, axis_z), 1.7, 16)
    wcyl(part, 'gunmetal', (-2.5, 0, axis_z), (-2.2, 0, axis_z), 1.25, 16)
    # короб затвора, крышка, боковые панели, жёлтые полосы
    wbox(part, 'gunmetal', (3.0, 0, 0.2), (5.6, 4.0, 3.8), bevel=0.6)
    wbox(part, 'paint', (2.8, 0, 2.2), (4.6, 3.0, 0.5), bevel=0.2)
    for side in (1, -1):
        wbox(part, 'dark', (3.0, side * 2.02, 0.0), (3.6, 0.12, 2.2), bevel=0.04)
        wbox(part, 'accent', (3.0, side * 2.1, 1.15), (3.2, 0.06, 0.18))
    for vent in range(4):
        wbox(part, 'dark', (1.6 + vent * 0.9, 2.1, -0.4), (0.45, 0.08, 1.2))
    # ручка для переноски и красный прицел на задней стойке
    for post_x in (1.0, 4.4):
        wbox(part, 'dark', (post_x, 0, 2.95), (0.5, 0.6, 0.9), bevel=0.12)
    wcyl(part, 'dark', (0.8, 0, 3.5), (4.6, 0, 3.5), 0.3, 10)
    wbox(part, 'glow_red', (0.8, 0, 3.95), (0.3, 0.4, 0.25))
    # подшипник блока стволов
    wcyl(part, 'gunmetal', (5.7, 0, axis_z), (7.0, 0, axis_z), 2.15, 18)
    wcyl(part, 'dark', (6.95, 0, axis_z), (7.0, 0, axis_z), 1.9, 18)
    # патронный ящик справа и лента патронов в короб
    wbox(part, 'paint', (1.8, -3.45, -1.3), (4.0, 2.2, 2.8), bevel=0.35)
    wbox(part, 'dark', (1.8, -3.45, 0.15), (4.1, 2.3, 0.2), bevel=0.05)
    for index in range(4):
        angle = math.pi / 2 * index / 3
        y = -3.3 + 1.15 * math.sin(angle)
        z = 0.65 + 0.75 * (1 - math.cos(angle))
        wcyl(part, 'brass', (2.0, y, z), (3.2, y, z), 0.28, 8)
        wcyl(part, 'gunmetal', (3.2, y, z), (3.6, y, z), 0.28, 8, radius_end=0.12)
        wbox(part, 'dark', (2.6, y, z - 0.3), (1.5, 0.5, 0.12))
    # опора снизу (на теге слота робота)
    wbox(part, 'dark', (2.0, 0, -2.1), (3.0, 2.6, 0.6), bevel=0.15)

    barrel = Part()
    radius = 1.15
    wcyl(barrel, 'dark', (0, 0, 0), (10.4, 0, 0), 0.45, 10)
    for index in range(6):
        angle = 2 * math.pi * index / 6
        y, z = radius * math.cos(angle), radius * math.sin(angle)
        # 30.11.2026: канал на 4,0 вглубь (до x 7,0), у ствола нет торцов - иначе торец закрывал бы канал
        wcyl(barrel, 'barrel', (0, y, z), (10.4, y, z), 0.38, 24, caps=False)
        hollow_muzzle(barrel, 'gunmetal', (10.4, y, z), (1, 0, 0), 0.6, 0.46, 0.25, BORE_DEPTH * 0.25 * 2)
    for clamp_x in (2.8, 6.4):
        wcyl(barrel, 'dark', (clamp_x, 0, 0), (clamp_x + 0.6, 0, 0), 1.75, 18)
    # дульный блок - кольцо и ступица (30.11.2026): сплошной торец перекрыл бы каналы стволов
    tube_ring(barrel, 'dark', (9.4, 0, 0), (1, 0, 0), 1.0, 1.8, 1.56)
    wcyl(barrel, 'dark', (9.4, 0, 0), (10.4, 0, 0), 0.72, 18)
    return part, 7.0 + 11.2, barrel, (7.0, 0, axis_z)


def decal(part, kind, center, normal, up, width, height, **extra):
    """надпись или знак на оружии (01.12.2026): kind 'text' (lines, color, background) или
    'triangle'; запекает bake_weapons.py"""
    entry = {'kind': kind, 'center': list(map(float, center)), 'normal': list(map(float, normal)),
             'up': list(map(float, up)), 'width': float(width), 'height': float(height)}
    entry.update(extra)
    part.decals.append(entry)


WHITE_TEXT = (238, 238, 232)
RED_TEXT = (200, 30, 26)


def hazard_band(part, x, length, half_y, half_z, thickness=0.18, z=0.0):
    """жёлто-чёрный пояс вокруг короба: четыре планки поверх граней"""
    wbox(part, 'hazard', (x, 0, z + half_z + thickness / 2), (length, 2 * half_y + 2 * thickness, thickness), bevel=0.04)
    wbox(part, 'hazard', (x, 0, z - half_z - thickness / 2), (length, 2 * half_y + 2 * thickness, thickness), bevel=0.04)
    for side in (-1, 1):
        wbox(part, 'hazard', (x, side * (half_y + thickness / 2), z), (length, thickness, 2 * half_z), bevel=0.04)


def emitter_lens(part, x, y, z, radius, glow='glow_cyan'):
    """линза излучателя (01.12.2026, по образцу Pinata): латунное кольцо, тёмная обойма,
    светящееся кольцо и стекло в середине; смотрит вперёд (+X)"""
    axis = np.array([1.0, 0, 0])
    origin = np.array([x, y, z], dtype=float)
    tube_ring(part, 'brass', origin, axis, radius * 0.45, radius, radius * 0.74)
    tube_ring(part, 'frame', origin, axis, radius * 0.3, radius * 0.74, radius * 0.56)
    lathe(part, glow, origin + axis * radius * 0.12, axis, [(0.0, radius * 0.56), (0.0, radius * 0.4)],
          WEAPON_MIN_SIDES, smooth=False)
    lathe(part, 'lens', origin + axis * radius * 0.05, axis,
          [(0.0, radius * 0.42), (radius * 0.12, radius * 0.38), (radius * 0.22, radius * 0.24), (radius * 0.27, 0.0)],
          WEAPON_MIN_SIDES, smooth=True)


def weapon_shmel():
    """SHMEL, лёгкие ракеты (01.12.2026, ярко, по образцу Pinata и Tulumbas): светлый короб,
    красные боковые панели с надписью DANGER, жёлто-чёрный пояс у среза, шесть пусковых труб
    3x2 с глубоким каналом и латунными кольцами, прицел сверху, номер и знаки. В трубах
    ракеты: красные боеголовки торчат из срезов (тот же день). Залп - 6 ракет (g_weapon.c,
    Robot_RocketSalvo: трубы там в том же порядке и на тех же местах)."""
    part = Part()
    bore = 0.62
    half_z = 2.7
    wbox(part, 'steel_light', (1.25, 0, 0), (3.5, 7, 2 * half_z), bevel=0.8)
    front_x, front_len = 6.25, 6.5                  # перед короба: x 3.0 .. 9.5, рамка вокруг каналов
    edge_y, edge_z = 2.0 + bore, 1.1 + bore
    wbox(part, 'steel_light', (front_x, 0, (half_z + edge_z) / 2), (front_len, 7, half_z - edge_z), bevel=0.3)
    wbox(part, 'steel_light', (front_x, 0, -(half_z + edge_z) / 2), (front_len, 7, half_z - edge_z), bevel=0.3)
    for side in (-1, 1):
        wbox(part, 'steel_light', (front_x, side * (3.5 + edge_y) / 2, 0), (front_len, 3.5 - edge_y, 2 * edge_z), bevel=0.15)
        wbox(part, 'frame', (front_x, side * 1.0, 0), (front_len, 2.0 - 2 * bore, 2 * edge_z))
        # красная боковая панель и тёмная рама сзади
        wbox(part, 'red_paint', (5.6, side * 3.56, 0), (5.6, 0.14, 3.8), bevel=0.05)
        decal(part, 'text', (5.6, side * 3.64, 0.75), (0, side, 0), (0, 0, 1), 4.2, 1.0, lines=['DANGER'], color=WHITE_TEXT)
        decal(part, 'text', (5.6, side * 3.64, -0.8), (0, side, 0), (0, 0, 1), 3.0, 0.7, lines=['SHMEL'], color=WHITE_TEXT)
        decal(part, 'triangle', (1.3, side * 3.51, 1.0), (0, side, 0), (0, 0, 1), 1.3, 1.15)
        decal(part, 'text', (1.3, side * 3.51, -0.9), (0, side, 0), (0, 0, 1), 2.4, 1.0, lines=['S-06'], color=RED_TEXT)
    wbox(part, 'frame', (front_x, 0, 0), (front_len, 2 * edge_y, 2 * (1.1 - bore)))
    wbox(part, 'frame', (-0.1, 0, 0), (0.6, 7.3, 2 * half_z + 0.3), bevel=0.25)
    hazard_band(part, 9.15, 0.6, 3.5, half_z, 0.16)
    wbox(part, 'gunmetal', (-0.8, 0, 0), (1.8, 4.5, 3.6), bevel=0.4)
    for column in (-2.0, 0, 2.0):
        for row in (-1.1, 1.1):
            hollow_muzzle(part, 'gunmetal', (3.0, column, row), (1, 0, 0), 6.7, 0.9, bore, 6.5)
            tube_ring(part, 'brass', (9.5, column, row), (1, 0, 0), 0.22, 0.92, bore + 0.02)
            # 01.12.2026: ракета в трубе - корпус в канале и красная боеголовка, торчит
            # из среза на 0,9 (срез с кольцом - x 9,72)
            wcyl(part, 'steel_light', (6.0, column, row), (9.35, column, row), 0.5, 16)
            lathe(part, 'red_paint', (9.35, column, row), (1, 0, 0),
                  [(0.0, 0.52), (0.45, 0.5), (0.85, 0.38), (1.12, 0.2), (1.27, 0.0)], 16, smooth=True)
    # прицел сверху: тёмный короб, красное стекло спереди
    wbox(part, 'frame', (3.2, 0.8, half_z + 0.45), (3.4, 1.8, 0.9), bevel=0.2)
    wcyl(part, 'glow_red', (4.9, 0.8, half_z + 0.45), (5.0, 0.8, half_z + 0.45), 0.3, 12)
    decal(part, 'text', (6.6, -0.9, half_z + 0.01), (0, 0, 1), (1, 0, 0), 2.6, 0.9, lines=['CAUTION'], color=(24, 24, 24), background=(236, 182, 34))
    decal(part, 'triangle', (1.4, -1.5, half_z + 0.01), (0, 0, 1), (1, 0, 0), 1.1, 1.0)
    return part, 9.8


def weapon_topor():
    """TOPOR, средняя автопушка: короб, длинный ствол с дульным тормозом, барабан."""
    part = Part()
    wbox(part, 'gunmetal', (4, 0, 0), (10, 5.5, 5.5), bevel=1.0)
    wbox(part, 'paint', (3, 0, 3.0), (7, 4, 1), bevel=0.4)
    wcyl(part, 'gunmetal', (9, 0, 0.5), (11, 0, 0.5), 2.2, 12)
    wcyl(part, 'barrel', (11, 0, 0.5), (20, 0, 0.5), 1.3, 32, caps=False)     # без торцов: канал идёт в ствол
    muzzle_brake(part, 'gunmetal', (20.8, 0, 0.5), (2.2, 3.0, 2.6), 0.75, 10.5, 0.4)   # канал до казённика
    wcyl(part, 'paint', (2, -3, -1), (2, -5.5, -1), 2.6, 14)
    wbox(part, 'accent', (6.5, 2.9, 0), (3, 0.4, 2), bevel=0.1)
    wbox(part, 'dark', (-1.4, 0, 0), (1.8, 4, 4), bevel=0.4)
    return part, 22.0


def weapon_iskra():
    """ISKRA, средняя плазма (01.12.2026, ярко, по образцу Pinata): светлый восьмигранный
    корпус с красными панелями DANGER и жёлто-чёрными поясами, ускоритель из красных катушек
    со светящимися кольцами, голова излучателя с латунной линзой, синие окна конденсаторов."""
    part = Part()
    z = 0.3
    wbox(part, 'steel_light', (3.5, 0, z), (9, 6.2, 5.8), bevel=1.3)
    wbox(part, 'gunmetal', (-1.2, 0, 0), (1.6, 4, 3.6), bevel=0.4)
    hazard_band(part, -0.55, 0.5, 3.1, 2.9, 0.16, z)
    hazard_band(part, 7.55, 0.5, 3.1, 2.9, 0.16, z)
    for side in (-1, 1):
        wbox(part, 'red_paint', (3.6, side * 3.14, z + 0.4), (5.6, 0.12, 2.8), bevel=0.05)
        decal(part, 'text', (3.6, side * 3.21, z + 1.0), (0, side, 0), (0, 0, 1), 3.8, 0.9, lines=['DANGER'], color=WHITE_TEXT)
        decal(part, 'text', (3.6, side * 3.21, z - 0.15), (0, side, 0), (0, 0, 1), 3.0, 0.75, lines=['P-14'], color=WHITE_TEXT)
        decal(part, 'triangle', (16.6, side * 2.51, z), (0, side, 0), (0, 0, 1), 1.4, 1.25)
        # конденсатор сбоку: тёмный цилиндр с синим окном
        wcyl(part, 'frame', (0.8, side * 3.45, z - 1.7), (6.2, side * 3.45, z - 1.7), 0.75, 16)
        wbox(part, 'glow_blue', (3.5, side * 4.17, z - 1.7), (3.6, 0.06, 0.5))
    # ускоритель: ствол, красные катушки, светящиеся кольца между ними
    wcyl(part, 'barrel', (8, 0, z), (15, 0, z), 1.35, 32)
    for coil in range(3):
        x = 8.6 + coil * 2.0
        tube_ring(part, 'red_paint', (x, 0, z), (1, 0, 0), 1.2, 2.25, 1.3)
        tube_ring(part, 'glow_cyan', (x + 1.2, 0, z), (1, 0, 0), 0.35, 1.95, 1.3)
    # голова излучателя
    wbox(part, 'steel_light', (16.6, 0, z), (3.6, 5.0, 5.0), bevel=1.0)
    hazard_band(part, 18.05, 0.55, 2.5, 2.5, 0.15, z)
    wbox(part, 'frame', (16.6, 0, z + 2.8), (2.4, 1.6, 0.7), bevel=0.2)
    emitter_lens(part, 18.4, 0, z, 1.9)
    # сверху: рукоять-рейка и надпись
    wbox(part, 'frame', (3.2, 0, z + 3.25), (5.5, 1.4, 0.7), bevel=0.2)
    decal(part, 'text', (6.4, 0, z + 2.91), (0, 0, 1), (1, 0, 0), 2.2, 0.75, lines=['CAUTION'], color=(24, 24, 24), background=(236, 182, 34))
    return part, 19.6


def weapon_taran():
    """TARAN, тяжёлое орудие: казённик, толстый ствол, дульный тормоз, противооткатники."""
    part = Part()
    wbox(part, 'paint', (5, 0, 0), (14, 9, 8), bevel=1.6, taper=(0.9, 0.9))
    wbox(part, 'accent', (5, 0, 4.2), (8, 6, 0.6), bevel=0.2)
    wcyl(part, 'gunmetal', (12, 0, 0.5), (15, 0, 0.5), 3.4, 16)
    wcyl(part, 'barrel', (15, 0, 0.5), (30, 0, 0.5), 2.2, 32, radius_end=2.0, caps=False)
    for offset in (-1, 1):
        wcyl(part, 'gunmetal', (11, offset * 2.8, -2.2), (22, offset * 2.8, -2.2), 0.8, 8)
    # канал 17,6 (было BORE_DEPTH * 2,4 = 19,2): дно перед торцом казённика (x 15), иначе торец в канале
    muzzle_brake(part, 'gunmetal', (31.5, 0, 0.5), (3.4, 5.2, 4.0), 1.2, 17.6, 0.6)
    for offset in (-1, 1):
        wbox(part, 'dark', (31.5, offset * 2.7, 0.5), (2.2, 0.6, 2.4))
    wbox(part, 'dark', (-2.6, 0, 0), (2.4, 6, 5), bevel=0.5)
    return part, 33.4


def weapon_kopyo():
    """KOPYO, тяжёлый рельсотрон (01.12.2026, ярко, по образцу Tulumbas): светлый казённый
    короб с красной рамкой и номером, две длинные направляющие сверху и снизу с красными
    рамками и знаками, между ними светящийся разряд, тёмные катушки по бокам, жёлто-чёрные
    наконечники, прицел с латунной линзой."""
    part = Part()
    wbox(part, 'steel_light', (2.5, 0, 0), (9, 8, 7), bevel=1.4)
    wbox(part, 'gunmetal', (-2.6, 0, 0), (2.2, 5.5, 5), bevel=0.5)
    hazard_band(part, 6.75, 0.5, 4.0, 3.5, 0.16)
    for side in (-1, 1):
        # красная рамка на боку казённика
        y = side * 4.03
        wbox(part, 'red_paint', (2.5, y, 2.2), (6.0, 0.08, 0.3))
        wbox(part, 'red_paint', (2.5, y, -2.2), (6.0, 0.08, 0.3))
        wbox(part, 'red_paint', (-0.35, y, 0), (0.3, 0.08, 4.7))
        wbox(part, 'red_paint', (5.35, y, 0), (0.3, 0.08, 4.7))
        decal(part, 'text', (2.5, side * 4.08, 0.5), (0, side, 0), (0, 0, 1), 4.6, 1.3, lines=['R-07'], color=RED_TEXT)
        decal(part, 'text', (2.5, side * 4.08, -1.2), (0, side, 0), (0, 0, 1), 4.0, 0.8, lines=['DANGER'], color=RED_TEXT)
    # две направляющие: сверху и снизу, между ними разряд
    for level in (1, -1):
        z = 0.5 + level * 2.3
        wbox(part, 'steel_light', (19, 0, z), (24, 4.4, 2.6), bevel=0.6)
        wbox(part, 'gunmetal', (19, 0, 0.5 + level * 0.9), (24, 2.4, 0.3))          # рельс к разряду
        wbox(part, 'hazard', (31.3, 0, z), (1.4, 4.6, 2.8), bevel=0.5)
        for side in (-1, 1):
            y = side * 2.22
            wbox(part, 'red_paint', (19, y, z + 0.95), (21, 0.08, 0.18))
            wbox(part, 'red_paint', (19, y, z - 0.95), (21, 0.08, 0.18))
            for x in (13, 25):
                decal(part, 'triangle', (x, side * 2.24, z), (0, side, 0), (0, 0, 1), 1.3, 1.15)
        decal(part, 'text', (20, 0, z + level * 1.31), (0, 0, level), (0, 1, 0), 6.0, 1.6, lines=['KOPYO'], color=RED_TEXT)
    wbox(part, 'glow_cyan', (19, 0, 0.5), (22, 0.5, 1.2))
    wbox(part, 'glow_blue', (19, 0, 0.5), (22.4, 1.6, 0.4))
    # катушки по бокам: тёмные, с красной полосой
    for coil in range(5):
        x = 9 + coil * 5
        for side in (-1, 1):
            wbox(part, 'frame', (x, side * 2.5, 0.5), (1.4, 0.6, 7.4), bevel=0.2)
            wbox(part, 'red_paint', (x, side * 2.82, 0.5), (0.5, 0.06, 5.0))
    # прицел сверху казённика: латунная линза вперёд
    wcyl(part, 'frame', (1.0, 0, 4.4), (5.6, 0, 4.4), 0.9, 18)
    emitter_lens(part, 5.6, 0, 4.4, 0.95, glow='glow_red')
    decal(part, 'text', (1.2, 0, 3.51), (0, 0, 1), (1, 0, 0), 2.6, 0.8, lines=['CAUTION'], color=(24, 24, 24), background=(236, 182, 34))
    return part, 32.6


WEAPONS = [('osa', weapon_osa), ('shmel', weapon_shmel), ('topor', weapon_topor),
           ('iskra', weapon_iskra), ('taran', weapon_taran), ('kopyo', weapon_kopyo)]


# ================================================================ текстуры, оболочки

def noise_texture(size, seed, base, spread):
    rng = np.random.default_rng(seed)
    image = np.zeros((size, size))
    for scale in (4, 16, 64):
        small = rng.normal(0, 1, (scale, scale))
        layer = np.array(Image.fromarray(((small + 3) * 40).clip(0, 255).astype(np.uint8)).resize((size, size), Image.BICUBIC)) / 255.0
        image += layer * spread / scale ** 0.3
    image = image - image.mean()
    return (np.asarray(base, dtype=float)[None, None, :] * (1.0 + image[..., None])).clip(0, 255)




def plain_texture(color, seed, size=128, spread=0.18):
    return Image.fromarray(noise_texture(size, seed, color, spread).astype(np.uint8))


def gun_texture(color, seed, size=128, lines=True):
    """оружие не запекается: панели и кромки нарисованы в текстуре."""
    image = plain_texture(color, seed, size, 0.2)
    if lines:
        draw = ImageDraw.Draw(image)
        dark = tuple(int(c * 0.55) for c in color)
        light = tuple(min(255, int(c * 1.25)) for c in color)
        for step in range(0, size, size // 4):
            draw.line([(0, step), (size, step)], fill=dark, width=1)
            draw.line([(0, step + 1), (size, step + 1)], fill=light, width=1)
        rng = np.random.default_rng(seed)
        for _ in range(18):
            x, y = rng.integers(2, size - 2, 2)
            draw.point((int(x), int(y)), fill=light)
    return image.filter(ImageFilter.GaussianBlur(0.4))


def icon_image(letter, color):
    image = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([4, 4, 60, 60], 8, fill=tuple(color) + (230,), outline=(20, 20, 20, 255), width=3)
    try:
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 40)
    except OSError:
        font = ImageFont.load_default()
    draw.text((32, 33), letter, fill=(255, 255, 255, 255), font=font, anchor='mm')
    return image


ROBOT_MATERIAL_COLORS = {'metal': (98, 102, 106), 'dark': (40, 40, 42), 'glow': (120, 230, 255), 'glass': (26, 42, 56),
                         'lamp': (255, 242, 214), 'indicator_red': (255, 46, 34),     # фары и габариты STRIZH (29.11.2026)
                         'chrome': (196, 198, 200), 'engine_glow': (236, 118, 52),    # шток и срезы сопел STRIZH
                         # 29.11.2026, проработка STRIZH: стёкла кабины и фар, раструб сопла цвета побежалости,
                         # кресло, экраны, мигающие огоньки
                         'canopy': (40, 58, 70), 'heat_metal': (128, 124, 118), 'cover_blue': (24, 104, 222), 'seat': (46, 44, 40), 'screen': (60, 220, 150),
                         'blink_red': (255, 50, 40), 'blink_green': (70, 255, 110), 'blink_amber': (255, 176, 40),
                         'blink_blue': (80, 160, 255),
                         'lamp_lens': (255, 228, 150), 'lamp_led': (200, 236, 255),
                         'lamp_tail': (240, 52, 36)}       # 30.11.2026: рифлёное стекло фар, рисунок - lamp_textures.py


def write_robot_materials(name, folder, palette, part_materials):
    """текстуры материалов по окраскам (их съест bake_walker.py), шейдеры для незапечённой модели и .skin."""
    shaders = []
    for scheme in SCHEMES:
        color, accent = palette[scheme]
        colors = dict(ROBOT_MATERIAL_COLORS, paint=color, accent=accent)
        for material, value in colors.items():
            seed = zlib.crc32(f'{name}{scheme}{material}'.encode()) % 1000
            if material == 'lamp_lens':
                lamp_textures.lamp_lens().save(os.path.join(folder, f'{material}_{scheme}.jpg'), quality=92)
            elif material == 'lamp_led':
                lamp_textures.lamp_led().save(os.path.join(folder, f'{material}_{scheme}.jpg'), quality=92)
            elif material == 'lamp_tail':
                lamp_textures.lamp_tail().save(os.path.join(folder, f'{material}_{scheme}.jpg'), quality=92)
            else:
                plain_texture(value, seed, 128, 0.04 if material in ('glow', 'glass') else 0.16).save(
                    os.path.join(folder, f'{material}_{scheme}.jpg'), quality=90)
            shader = f'models/players/{name}/{material}_{scheme}'
            image = f'{shader}.jpg'
            if material in ('glow', 'lamp', 'lamp_lens', 'lamp_led', 'lamp_tail', 'indicator_red', 'engine_glow', 'screen') or material.startswith('blink_'):
                body = f'\t{{\n\t\tmap {image}\n\t\trgbGen identity\n\t}}\n'
            else:
                body = f'\t{{\n\t\tmap {image}\n\t\trgbGen lightingDiffuse\n\t}}\n'
            shaders.append(f'{shader}\n{{\n{body}}}\n')
        for part, (materials, tags) in part_materials.items():
            lines = [f'{material},models/players/{name}/{material}_{scheme}' for material in materials] + [f'{tag},' for tag in tags]
            with open(os.path.join(folder, f'{part}_{scheme}.skin'), 'w') as handle:
                handle.write('\n'.join(lines) + '\n')
        icon_image(name[0].upper(), color).save(os.path.join(folder, f'icon_{scheme}.tga'))
    return shaders


WEAPON_MATERIALS = {'gunmetal': (84, 88, 92), 'dark': (36, 36, 38), 'barrel': (58, 60, 64), 'paint': (104, 110, 96), 'accent': (214, 168, 48),
                    'glow_cyan': (130, 235, 255), 'glow_red': (255, 70, 40),
                    'brass': (176, 128, 64),      # 29.11.2026: патроны в ленте (OSA)
                    # 01.12.2026: яркие орудия (SHMEL, ISKRA, KOPYO), те же цвета в bake_weapons.py
                    'steel_light': (178, 182, 186), 'red_paint': (196, 34, 30), 'frame': (60, 62, 68),
                    'hazard': (236, 182, 34), 'lens': (26, 44, 56), 'glow_white': (225, 248, 255), 'glow_blue': (80, 150, 255),
                    # 05.12.2026: канал ствола - почти чёрный, без освещения (свой шейдер в bake_weapons.py)
                    'bore': (30, 30, 32)}


def write_weapon_materials(folder):
    shaders = []
    for material, color in WEAPON_MATERIALS.items():
        glowing = material.startswith('glow')
        gun_texture(color, zlib.crc32(material.encode()) % 1000, 128, not glowing).save(os.path.join(folder, f'{material}.jpg'), quality=90)
        shader = f'models/robotweapons/{material}'
        if glowing:
            body = f'\t{{\n\t\tmap {shader}.jpg\n\t\trgbGen wave sin 0.9 0.1 0 0.5\n\t}}\n'
        else:
            shine = 0.55 if material in ('gunmetal', 'dark') else 0.35
            body = (f'\t{{\n\t\tmap {shader}.jpg\n\t\trgbGen lightingDiffuse\n\t}}\n'
                    f'\t{{\n\t\tmap models/players/walker/env_shine.jpg\n\t\ttcGen environment\n'
                    f'\t\tblendFunc GL_SRC_ALPHA GL_ONE\n\t\trgbGen const ( {shine:.2f} {shine:.2f} {shine:.2f} )\n'
                    f'\t\talphaGen lightingSpecular\n\t}}\n')
        shaders.append(f'{shader}\n{{\n{body}}}\n')
    return shaders


CYCLES = {'LEGS_WALKCR', 'LEGS_WALK', 'LEGS_RUN', 'LEGS_BACK', 'LEGS_SWIM'}


def animation_cfg(name, stride_time=1.0):
    lines = [f'// animation config file for the {name} robot (generated by make_robots.py)',
             '// first frame, num frames, looping frames, frames per second', '', 'sex n', 'footsteps mech',
             'headoffset 0 0 0', '']
    frame = 0
    for title, frames in DEATHS:
        lines.append(f'{frame}\t{frames}\t0\t15\t\t// {title}'); frame += frames
    fps_torso = {'TORSO_DROP': 20, 'TORSO_RAISE': 20}
    loops = {'TORSO_STAND': 15}
    for title, frames in TORSO:
        lines.append(f'{frame}\t{frames}\t{loops.get(title, 0)}\t{fps_torso.get(title, 15)}\t\t// {title}'); frame += frames
    looping = {'LEGS_WALKCR', 'LEGS_WALK', 'LEGS_RUN', 'LEGS_BACK', 'LEGS_SWIM', 'LEGS_IDLE', 'LEGS_IDLECR', 'LEGS_TURN'}
    for title, frames, fps in LEGS:
        if title in CYCLES and stride_time != 1.0:
            fps = round(fps / stride_time)
        lines.append(f'{frame}\t{frames}\t{frames if title in looping else 0}\t{fps}\t\t// {title}'); frame += frames
    return '\n'.join(lines) + '\n'


# скругление рёбер брони по роботам (материал -> доля наименьшего размера тела), как фаски
# бетона: на скруглении ловится блик, по нему же запекание кладёт потёртости кромок
ROBOT_ROUNDING = {'strizh': {'paint': 0.16, 'accent': 0.16, 'metal': 0.14, 'dark': 0.12},
                  'molot': {'paint': 0.14, 'accent': 0.14, 'metal': 0.12, 'dark': 0.1}}


def build_robot(robot):
    global ROUND_MATERIALS
    ROUND_MATERIALS = ROBOT_ROUNDING.get(robot.__name__, {})
    name, spec, upper_root, body, head_root, palette = robot()
    folder = os.path.join(OUT, 'models', 'players', name)
    os.makedirs(folder, exist_ok=True)
    legs = Legs(spec)
    ROUND_MATERIALS = {}
    lower_animations = legs_animations(legs)
    # гидроцилиндры: расстояние палец - проушина во всех кадрах должно лежать в заданном
    # размахе (иначе шток выходит из корпуса); при выходе - предупреждение
    for child, barrel, rod, stroke in legs.actuators:
        reach = [np.linalg.norm(child.translation + quat_rotate(rotation, rod.translation) - barrel.translation)
                 for animation, _ in lower_animations for _, rotation in child.keys[animation]]
        if stroke and (min(reach) < stroke[0] - 0.05 or max(reach) > stroke[1] + 0.05):
            print(f'WARNING {name}: actuator {barrel.name} reach {min(reach):.2f}-{max(reach):.2f}, built for {stroke[0]}-{stroke[1]}')
    lower_materials = write_glb(os.path.join(folder, 'lower.glb'), legs.root, lower_animations, ROBOT_SCALE)
    upper_animations = torso_animations(upper_root, body)
    body_scale = spec.get('body_scale', 1.0)        # корпус крупнее (STRIZH): меньше единиц Quake в единице glTF
    upper_materials = write_glb(os.path.join(folder, 'upper.glb'), upper_root, upper_animations, ROBOT_SCALE / body_scale)
    head_materials = write_glb(os.path.join(folder, 'head.glb'), head_root, [], ROBOT_SCALE / body_scale)
    with open(os.path.join(folder, 'animation.cfg'), 'w') as handle:
        handle.write(animation_cfg(name, spec.get('stride_time', 1.0)))
    upper_tags = [node.name for node in collect(upper_root) if node.name.startswith('tag_')]
    shaders = write_robot_materials(name, folder, palette, {
        'lower': (lower_materials, ['tag_torso']),
        'upper': (upper_materials, upper_tags),
        'head': (head_materials, ['tag_head'])})
    triangles = sum(node.part.triangles() for root in (legs.root, upper_root, head_root) for node in collect(root) if node.part)
    print(f'{name}: {triangles} triangles, frames {sum(f for _, f in lower_animations)}/{sum(f for _, f in upper_animations)}')
    return shaders


def add_glb_decals(path, decals):
    """надписи оружия в asset.extras.walker_decals (координаты glTF: q2g), для bake_weapons.py"""
    data = open(path, 'rb').read()
    length = struct.unpack('<I', data[12:16])[0]
    document = json.loads(data[20:20 + length])
    binary = data[20 + length + 8:]
    converted = []
    for entry in decals:
        item = dict(entry)
        for key in ('center', 'normal', 'up'):
            item[key] = q2g(entry[key])
        converted.append(item)
    document['asset'].setdefault('extras', {})['walker_decals'] = converted
    text = json.dumps(document, separators=(',', ':')).encode()
    text += b' ' * ((4 - len(text) % 4) % 4)
    total = 12 + 8 + len(text) + 8 + len(binary)
    with open(path, 'wb') as handle:
        handle.write(struct.pack('<III', 0x46546C67, 2, total))
        handle.write(struct.pack('<II', len(text), 0x4E4F534A)); handle.write(text)
        handle.write(struct.pack('<II', len(binary), 0x004E4942)); handle.write(binary)


def build_weapons():
    folder = os.path.join(OUT, 'models', 'robotweapons')
    os.makedirs(folder, exist_ok=True)
    for name, make in WEAPONS:
        made = make()
        part, muzzle = made[0], made[1]
        root = Node(f'{name}_root')
        Node(name, (0, 0, 0), part, root)
        Node('tag_flash', (muzzle, 0, 0.4), None, root)
        if len(made) > 2:
            # 29.11.2026: вращающийся блок стволов - своя модель <id>_barrel.glb, её ось - +X
            # от тега tag_barrel (cgame крутит её вокруг этой оси, cg_weapons.c)
            barrel, barrel_origin = made[2], made[3]
            Node('tag_barrel', barrel_origin, None, root)
            barrel_root = Node(f'{name}_barrel_root')
            Node(f'{name}_barrel', (0, 0, 0), barrel, barrel_root)
            write_glb(os.path.join(folder, f'{name}_barrel.glb'), barrel_root, [], 1.0, 'models/robotweapons')
            print(f'weapon {name}: barrels {barrel.triangles()} triangles, axis from {barrel_origin}')
        write_glb(os.path.join(folder, f'{name}.glb'), root, [], 1.0, 'models/robotweapons')
        if part.decals:
            add_glb_decals(os.path.join(folder, f'{name}.glb'), part.decals)
        print(f'weapon {name}: {part.triangles()} triangles, muzzle at {muzzle}')
    return write_weapon_materials(folder)


def main():
    shaders = ['// WALKER robots STRIZH and MOLOT (before baking) and the weapons of the robot slots,',
               '// generated by walker/tools/make_robots.py\n']
    for robot in (strizh, molot):
        shaders += build_robot(robot)
    shaders += build_weapons()
    os.makedirs(os.path.join(OUT, 'scripts'), exist_ok=True)
    with open(os.path.join(OUT, 'scripts', 'walker_robots.shader'), 'w') as handle:
        handle.write('\n'.join(shaders))


if __name__ == '__main__':
    main()
