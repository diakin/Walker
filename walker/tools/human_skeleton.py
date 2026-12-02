#!/usr/bin/env python3
"""Скелет кинематической модели человека (human_kinematics.py): настоящие кости.

Кости - сетки модели OpenSim Rajagopal 2016 (репозиторий opensim-org/opensim-models: модель
Models/Rajagopal/Rajagopal2016.osim, сетки Geometry/*.vtp). Модель задаёт тела, смещения
суставов и сетки костей в осях тел; в нулевой позе оси всех тел совпадают с осями земли, так
что начало тела = начало родителя + (смещение сустава в родителе - смещение в ребёнке).

Оси OpenSim: x вперёд, y вверх, z вправо; оси модели: x вперёд, y влево, z вверх.

Кости раскладываются по 21 сегменту модели: каждая кость переносится от сустава OpenSim к
суставу модели, поворачивается по оси сегмента (проксимальный -> дистальный сустав) с
сохранением направления «вперёд» и масштабируется: вдоль оси - по длине сегмента модели,
поперёк - по росту. Туловище OpenSim одно тело; позвонки и диски делятся на поясницу, грудной
отдел и шею по дискам L5/S1, T12/L1, C7/T1; рёбра и грудина - грудной отдел, лопатка и ключица -
сегмент ключицы, череп и челюсть - голова.

  human_skeleton.py <opensim-models> --measure          опорные точки скелета, доли роста
  human_skeleton.py <opensim-models> <out.json>         кости в осях сегментов (для страницы)
  human_skeleton.py <opensim-models> --figure <png>     скелет в нулевой позе и в трофее
"""
import base64
import json
import math
import os
import sys
import xml.etree.ElementTree as ElementTree

import numpy as np

MODEL = 'Models/Rajagopal/Rajagopal2016.osim'
# OpenSim (x вперёд, y вверх, z вправо) -> модель (x вперёд, y влево, z вверх)
AXES_FROM_OPENSIM = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])


def read_vtp(path):
    """сетка VTK PolyData (текстовая): точки и треугольники (многоугольники - веером)"""
    root = ElementTree.parse(path).getroot()
    piece = root.find('PolyData/Piece')

    def array(element):
        if element.get('format') != 'ascii':
            raise ValueError(f'{path}: формат {element.get("format")} не поддержан')
        return np.array(element.text.split(), dtype=float)
    points = array(piece.find('Points/DataArray')).reshape(-1, 3)
    arrays = {element.get('Name'): array(element).astype(np.int64) for element in piece.findall('Polys/DataArray')}
    triangles, start = [], 0
    for end in arrays['offsets']:
        polygon = arrays['connectivity'][start:end]
        triangles.extend((polygon[0], polygon[index], polygon[index + 1]) for index in range(1, len(polygon) - 1))
        start = end
    return points, np.array(triangles, dtype=np.int64)


def components(count, triangles):
    """метка связной части для каждой вершины"""
    parent = np.arange(count)

    def find(item):
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item
    for first, second, third in triangles:
        for other in (second, third):
            root_first, root_other = find(first), find(other)
            if root_first != root_other:
                parent[root_first] = root_other
    return np.array([find(item) for item in range(count)])


def split(points, triangles):
    """связные части сетки: [(точки, треугольники)]"""
    labels = components(len(points), triangles)
    parts = []
    for label in np.unique(labels[triangles[:, 0]]):
        keep = labels[triangles[:, 0]] == label
        used = np.unique(triangles[keep])
        remap = np.full(len(points), -1)
        remap[used] = np.arange(len(used))
        parts.append((points[used], remap[triangles[keep]]))
    return parts


class OpenSimSkeleton:
    """тела модели OpenSim в нулевой позе: начала тел и сетки костей в осях модели, метры"""

    def __init__(self, folder):
        self.folder = folder
        root = ElementTree.parse(os.path.join(folder, MODEL)).getroot().find('Model')
        offsets = {}
        self.joints = {}
        for joint in root.find('JointSet/objects'):
            frames = {frame.get('name'): (frame.findtext('socket_parent').split('/')[-1],
                                          np.array(frame.findtext('translation').split(), dtype=float))
                      for frame in joint.find('frames')}
            parent_body, parent_offset = frames[joint.findtext('socket_parent_frame')]
            child_body, child_offset = frames[joint.findtext('socket_child_frame')]
            self.joints[joint.get('name')] = (parent_body, child_body)
            offsets[child_body] = (parent_body, parent_offset - child_offset)
        self.origin = {'ground': np.zeros(3)}

        def origin(body):
            if body not in self.origin:
                parent, offset = offsets[body]
                self.origin[body] = origin(parent) + offset
            return self.origin[body]
        for body in offsets:
            origin(body)
        self.meshes = {}
        for body in root.find('BodySet/objects'):
            name = body.get('name')
            for mesh in body.findall('attached_geometry/Mesh'):
                frame = mesh.findtext('socket_frame')
                assert frame in ('..', f'/bodyset/{name}'), (name, frame)
                scale = np.array((mesh.findtext('scale_factors') or '1 1 1').split(), dtype=float)
                file_name = mesh.findtext('mesh_file')
                points, triangles = read_vtp(os.path.join(folder, 'Geometry', file_name))
                world = (points * scale + self.origin[name]) @ AXES_FROM_OPENSIM.T
                self.meshes.setdefault(name, []).append((file_name, world, triangles))

    def point(self, body, local=(0, 0, 0)):
        """точка в осях тела OpenSim -> модель, метры"""
        return (self.origin[body] + np.asarray(local, dtype=float)) @ AXES_FROM_OPENSIM.T

    def mesh(self, body, file_name):
        for name, points, triangles in self.meshes[body]:
            if name == file_name:
                return points, triangles
        raise KeyError(file_name)


def torso_parts(skeleton):
    """позвонки и диски по высоте; рёбра, грудина, лопатки, ключицы - по форме и стороне"""
    spine = split(*skeleton.mesh('torso', 'hat_spine.vtp'))
    discs = sorted((part for part in spine if len(part[1]) < 60 and np.ptp(part[0][:, 2]) < 0.02),
                   key=lambda part: part[0][:, 2].mean())
    ribs = split(*skeleton.mesh('torso', 'hat_ribs_scap.vtp'))
    return spine, discs, ribs


def landmarks(skeleton):
    """опорные точки скелета OpenSim в осях модели, метры от пола; рост - до темени"""
    spine, discs, ribs = torso_parts(skeleton)
    disc_centre = [part[0].mean(axis=0) for part in discs]
    # диски снизу вверх: L5/S1, L4/L5, L3/L4, L2/L3, L1/L2, T12/L1, ... T1/T2, C7/T1, шейные
    assert len(discs) >= 18, len(discs)
    skull, _ = skeleton.mesh('torso', 'hat_skull.vtp')
    top_vertebra = max(spine, key=lambda part: part[0][:, 2].max())
    points = {}
    for side, sign in (('l', 1), ('r', -1)):
        points[f'hip_{side}'] = skeleton.point(f'femur_{side}')
        points[f'knee_{side}'] = skeleton.point(f'tibia_{side}')
        points[f'ankle_{side}'] = skeleton.point(f'talus_{side}')
        points[f'toes_{side}'] = skeleton.point(f'toes_{side}')
        points[f'shoulder_{side}'] = skeleton.point(f'humerus_{side}')
        points[f'elbow_{side}'] = skeleton.point(f'ulna_{side}')
        points[f'wrist_{side}'] = skeleton.point(f'hand_{side}')
        foot = np.concatenate([mesh[1] for body in (f'calcn_{side}', f'toes_{side}') for mesh in skeleton.meshes[body]])
        points[f'toe_tip_{side}'] = foot[np.argmax(foot[:, 0])]
        points[f'heel_{side}'] = foot[np.argmin(foot[:, 0])]
        hand = np.concatenate([mesh[1] for mesh in skeleton.meshes[f'hand_{side}'] if 'middle_distal' in mesh[0]])
        points[f'fingertip_{side}'] = hand[np.argmin(hand[:, 2])]
        thumb = np.concatenate([mesh[1] for mesh in skeleton.meshes[f'hand_{side}'] if 'thumb_distal' in mesh[0]])
        points[f'thumb_{side}'] = thumb[np.argmin(thumb[:, 2])]
        clavicle = [part for part in ribs if len(part[1]) > 400 and np.ptp(part[0][:, 1]) > 0.1
                    and np.ptp(part[0][:, 2]) < 0.06 and np.sign(part[0][:, 1].mean()) == sign][0]
        medial = np.abs(clavicle[0][:, 1]) < np.abs(clavicle[0][:, 1]).min() + 0.012
        points[f'clavicle_{side}'] = clavicle[0][medial].mean(axis=0)       # середина внутреннего конца ключицы
    points['pelvis'] = (points['hip_l'] + points['hip_r']) / 2
    points['lumbar'] = disc_centre[0]
    points['thoracic'] = disc_centre[5]
    points['neck'] = disc_centre[17]
    points['head'] = np.array([top_vertebra[0][:, 0].mean(), 0.0, top_vertebra[0][:, 2].max()])
    points['vertex'] = skull[np.argmax(skull[:, 2])]
    ground = min(points['heel_l'][2], points['toe_tip_l'][2])
    floor = np.concatenate([mesh[1] for body in ('calcn_l', 'toes_l') for mesh in skeleton.meshes[body]])[:, 2].min()
    for name in points:
        points[name] = points[name] - np.array([0, 0, floor])
    return points, ground - floor


def measure(folder):
    skeleton = OpenSimSkeleton(folder)
    points, _ = landmarks(skeleton)
    stature = points['vertex'][2]
    print(f'рост модели OpenSim до темени: {stature:.3f} м')
    for name in ('pelvis', 'hip_l', 'lumbar', 'thoracic', 'neck', 'head', 'vertex', 'clavicle_l', 'shoulder_l', 'elbow_l',
                 'wrist_l', 'fingertip_l', 'thumb_l', 'knee_l', 'ankle_l', 'heel_l', 'toes_l', 'toe_tip_l'):
        forward, lateral, height = points[name] / stature
        print(f'  {name:12s} вперёд {forward:+.4f}  вбок {lateral:+.4f}  высота {height:.4f}')
    for upper, lower in (('hip_l', 'knee_l'), ('knee_l', 'ankle_l'), ('shoulder_l', 'elbow_l'), ('elbow_l', 'wrist_l'),
                         ('wrist_l', 'fingertip_l')):
        print(f'  длина {upper}-{lower}: {np.linalg.norm(points[upper] - points[lower]) / stature:.4f}')


# ---------------------------------------------------------------- раскладка по сегментам модели

LIMBS = {
    # сегмент: (тела OpenSim, проксимальная точка, дистальная точка, подсказка «вперёд» или «вверх»)
    'thigh': (['femur'], 'hip', 'knee', 'forward'),
    'shank': (['tibia', 'patella'], 'knee', 'ankle', 'forward'),
    'foot': (['talus', 'calcn'], 'ankle', 'toes', 'up'),
    'toes': (['toes'], 'toes', 'toe_tip', 'up'),
    'upper_arm': (['humerus'], 'shoulder', 'elbow', 'forward'),
    # предплечье и кисть: у OpenSim в нулевой позе ладонь вперёд (большой палец снаружи), у модели -
    # к бедру (большой палец вперёд): поворот по направлению от запястья к большому пальцу
    'forearm': (['ulna', 'radius'], 'elbow', 'wrist', 'thumb'),
    'hand': (['hand'], 'wrist', 'fingertip', 'thumb'),
}
TRUNK = {'abdomen': ('lumbar', 'thoracic'), 'thorax': ('thoracic', 'neck'), 'neck': ('neck', 'head'), 'head': ('head', 'vertex')}


def unit(vector):
    vector = np.asarray(vector, dtype=float)
    return vector / np.linalg.norm(vector)


def aligning(source_axis, source_hint, target_axis, target_hint):
    """поворот: ось точно в ось, подсказка - насколько можно в подсказку"""
    def frame(axis, hint):
        axis = unit(axis)
        side = unit(np.cross(axis, hint))
        return np.column_stack([axis, side, np.cross(axis, side)])
    return frame(target_axis, target_hint) @ frame(source_axis, source_hint).T


class Placement:
    """перенос кости из скелета OpenSim к суставу модели: вдоль оси - по длине сегмента, поперёк - по росту"""

    def __init__(self, source_start, source_end, target_start, target_end, hint, across, target_hint=None):
        self.source_start = source_start
        self.axis = unit(source_end - source_start)
        self.along = np.linalg.norm(target_end - target_start) / np.linalg.norm(source_end - source_start)
        self.across = across
        self.rotation = aligning(source_end - source_start, hint, target_end - target_start,
                                 hint if target_hint is None else target_hint)
        self.target_start = target_start

    def __call__(self, points):
        offset = points - self.source_start
        along = np.outer(offset @ self.axis, self.axis)
        return (along * self.along + (offset - along) * self.across) @ self.rotation.T + self.target_start


def placed_bones(folder, height=180.0):
    """кости в осях сегментов модели (нулевая поза), см: {сегмент: [(имя, точки, треугольники)]}"""
    import human_kinematics as hk
    skeleton = OpenSimSkeleton(folder)
    source, _ = landmarks(skeleton)
    stature = source['vertex'][2]
    across = height / 100.0 / stature
    frames, target, _ = hk.forward({}, height)
    source = {name: value * 100.0 for name, value in source.items()}             # см
    floor = np.concatenate([mesh[1] for body in ('calcn_l', 'toes_l') for mesh in skeleton.meshes[body]])[:, 2].min()

    def centimetres(points):
        return (points - np.array([0, 0, floor])) * 100.0
    bones = {}

    def put(segment, name, points, triangles, placement):
        origin = target[hk.SEGMENTS[segment][1]]
        rotation = frames[segment][0]
        bones.setdefault(segment, []).append((name, (placement(points) - origin) @ rotation, triangles))
    forward, up = np.array([1.0, 0, 0]), np.array([0, 0, 1.0])
    for side in ('l', 'r'):
        for segment, (bodies, start, end, hint) in LIMBS.items():
            if hint == 'thumb':
                source_hint = source[f'thumb_{side}'] - source[f'wrist_{side}']
                target_hint = target[f'thumb_{side}'] - target[f'wrist_{side}']
            else:
                source_hint = target_hint = forward if hint == 'forward' else up
            placement = Placement(source[f'{start}_{side}'], source[f'{end}_{side}'], target[f'{start}_{side}'],
                                  target[f'{end}_{side}'], source_hint, across, target_hint)
            for body in bodies:
                for name, points, triangles in skeleton.meshes[f'{body}_{side}']:
                    put(f'{segment}_{side}', name, centimetres(points), triangles, placement)
    # таз: от середины между тазобедренными суставами к L5/S1, поперёк - по ширине таза модели
    hips = np.linalg.norm(target['hip_l'] - target['hip_r']) / np.linalg.norm(source['hip_l'] - source['hip_r'])
    placement = Placement(source['pelvis'], source['lumbar'], target['pelvis'], target['lumbar'], np.array([0, 1.0, 0]), hips)
    for name, points, triangles in skeleton.meshes['pelvis']:
        put('pelvis', name, centimetres(points), triangles, placement)
    # туловище: части по высоте центра между опорными дисками
    spine, discs, ribs = torso_parts(skeleton)
    trunk_places = {segment: Placement(source[start], source[end], target[start], target[end], forward, across)
                    for segment, (start, end) in TRUNK.items()}
    heights = [source['thoracic'][2], source['neck'][2], source['head'][2]]
    for index, (points, triangles) in enumerate(spine):
        centre = centimetres(points).mean(axis=0)[2]
        segment = 'abdomen' if centre < heights[0] else 'thorax' if centre < heights[1] else 'neck'
        put(segment, f'spine_{index}', centimetres(points), triangles, trunk_places[segment])
    for side, sign in (('l', 1), ('r', -1)):
        shoulder = Placement(source[f'clavicle_{side}'], source[f'shoulder_{side}'], target[f'clavicle_{side}'],
                             target[f'shoulder_{side}'], up, across)
        for index, (points, triangles) in enumerate(ribs):
            girdle = len(triangles) > 400 and abs(points[:, 1].mean()) > 0.08
            if girdle and np.sign(points[:, 1].mean()) == sign:
                put(f'clavicle_{side}', f'girdle_{index}', centimetres(points), triangles, shoulder)
    for index, (points, triangles) in enumerate(ribs):
        if not (len(triangles) > 400 and abs(points[:, 1].mean()) > 0.08):
            put('thorax', f'ribs_{index}', centimetres(points), triangles, trunk_places['thorax'])
    for name in ('hat_skull.vtp', 'hat_jaw.vtp'):
        points, triangles = skeleton.mesh('torso', name)
        put('head', name, centimetres(points), triangles, trunk_places['head'])
    return bones


def simplified(points, triangles, ratio):
    import meshoptimizer
    if ratio >= 1.0 or len(triangles) < 200:
        return points, triangles
    indices = triangles.astype(np.uint32).ravel()
    destination = np.zeros_like(indices)
    count = meshoptimizer.simplify(destination, indices, points.astype(np.float32),
                                   target_index_count=max(int(len(indices) * ratio) // 3 * 3, 60), target_error=0.01)
    faces = destination[:count].reshape(-1, 3)
    used = np.unique(faces)
    remap = np.full(len(points), -1)
    remap[used] = np.arange(len(used))
    return points[used], remap[faces]


def vertex_normals(points, triangles):
    normals = np.zeros_like(points)
    corner = points[triangles]
    face = np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0])
    for index in range(3):
        np.add.at(normals, triangles[:, index], face)
    return normals / (np.linalg.norm(normals, axis=1, keepdims=True) + 1e-12)


def pack(bones, segments, ratio=0.5):
    """для страницы: вершины (int16, 0,01 см), нормали (int8), сегмент вершины (uint8),
    треугольники (uint32) - base64; один буфер на весь скелет"""
    positions, normals, owners, faces, offset = [], [], [], [], 0
    for segment_index, segment in enumerate(segments):
        for name, points, triangles in bones.get(segment, []):
            points, triangles = simplified(points, triangles, ratio)
            # обход треугольников - наружу (по нормалям сетки)
            normal = vertex_normals(points, triangles)
            positions.append(points)
            normals.append(normal)
            owners.append(np.full(len(points), segment_index))
            faces.append(triangles + offset)
            offset += len(points)
    positions, normals = np.concatenate(positions), np.concatenate(normals)
    owners, faces = np.concatenate(owners), np.concatenate(faces)
    assert np.abs(positions).max() < 327, np.abs(positions).max()

    def encode(array):
        return base64.b64encode(np.ascontiguousarray(array).tobytes()).decode('ascii')
    return {'positions': encode(np.round(positions * 100).astype('<i2')), 'normals': encode(np.round(normals * 127).astype('i1')),
            'segments': encode(owners.astype('u1')), 'triangles': encode(faces.astype('<u4')),
            'vertex_count': int(len(positions)), 'triangle_count': int(len(faces)), 'segment_names': list(segments),
            'source': 'OpenSim Rajagopal 2016 (opensim-org/opensim-models), сетки костей Geometry/*.vtp'}


def posed(data, frames):
    """вершины скелета в позе: каждая вершина - в осях своего сегмента"""
    positions = np.frombuffer(base64.b64decode(data['positions']), dtype='<i2').reshape(-1, 3) / 100.0
    normals = np.frombuffer(base64.b64decode(data['normals']), dtype='i1').reshape(-1, 3) / 127.0
    owners = np.frombuffer(base64.b64decode(data['segments']), dtype='u1')
    faces = np.frombuffer(base64.b64decode(data['triangles']), dtype='<u4').reshape(-1, 3)
    world, turned = np.zeros_like(positions), np.zeros_like(normals)
    for index, segment in enumerate(data['segment_names']):
        rotation, origin = frames[segment]
        keep = owners == index
        world[keep] = positions[keep] @ rotation.T + origin
        turned[keep] = normals[keep] @ rotation.T
    return world, turned, faces


def render(points, normals, faces, yaw, pitch, size=420, centre=None, radius=None):
    """простой растеризатор с буфером глубины: вид с направления yaw/pitch (градусы)"""
    yaw, pitch = math.radians(yaw), math.radians(pitch)
    back = np.array([math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), math.sin(pitch)])
    right = unit(np.array([-back[1], back[0], 0.0]))
    up = np.cross(back, right)
    centre = (points.min(axis=0) + points.max(axis=0)) / 2 if centre is None else np.asarray(centre)
    radius = np.ptp(points, axis=0).max() * 0.55 if radius is None else radius
    relative = points - centre
    screen_x = (relative @ right / radius + 1) * size / 2
    screen_y = (1 - relative @ up / radius) * size / 2
    depth = relative @ back
    light = unit(np.array([0.5, -0.4, 0.8]))
    tone = 60 + 170 * np.clip(normals @ light, 0, 1) + 25 * np.clip(normals @ back, 0, 1)
    image = np.full((size, size), 245.0)
    zbuffer = np.full((size, size), -1e9)
    for face in faces:
        xs, ys, ds = screen_x[face], screen_y[face], depth[face]
        x0, x1 = int(max(xs.min(), 0)), int(min(xs.max() + 1, size))
        y0, y1 = int(max(ys.min(), 0)), int(min(ys.max() + 1, size))
        if x1 <= x0 or y1 <= y0:
            continue
        denominator = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
        if abs(denominator) < 1e-9:
            continue
        grid_x, grid_y = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        weight_a = ((ys[1] - ys[2]) * (grid_x - xs[2]) + (xs[2] - xs[1]) * (grid_y - ys[2])) / denominator
        weight_b = ((ys[2] - ys[0]) * (grid_x - xs[2]) + (xs[0] - xs[2]) * (grid_y - ys[2])) / denominator
        weight_c = 1 - weight_a - weight_b
        inside = (weight_a >= 0) & (weight_b >= 0) & (weight_c >= 0)
        pixel = weight_a * ds[0] + weight_b * ds[1] + weight_c * ds[2]
        region = zbuffer[y0:y1, x0:x1]
        update = inside & (pixel > region)
        region[update] = pixel[update]
        image[y0:y1, x0:x1][update] = (weight_a * tone[face[0]] + weight_b * tone[face[1]] + weight_c * tone[face[2]])[update]
    return image


def figure(folder, out):
    """нулевая поза спереди, сбоку, сзади и положение трофея в три четверти"""
    import human_kinematics as hk
    from PIL import Image
    data = pack(placed_bones(folder), list(hk.SEGMENTS))
    frames, _, _ = hk.forward({}, 180.0)
    zero = posed(data, frames)
    trophy, _, _, _ = hk.trophy_pose(180.0)
    frames, _, _ = hk.forward(trophy, 180.0)
    serve = posed(data, frames)
    tiles = [render(*zero, yaw, 4) for yaw in (0, 90, 180)] + [render(*serve, 35, 12)]
    Image.fromarray(np.concatenate(tiles, axis=1).astype(np.uint8)).save(out)


def main(argv):
    if len(argv) == 4 and argv[2] == '--figure':
        figure(argv[1], argv[3])
        return 0
    if len(argv) == 3 and argv[2] == '--measure':
        measure(argv[1])
        return 0
    if len(argv) == 3:
        import human_kinematics as hk
        bones = placed_bones(argv[1])
        data = pack(bones, list(hk.SEGMENTS))
        with open(argv[2], 'w') as stream:
            json.dump(data, stream)
        print(f'{argv[2]}: {data["vertex_count"]} вершин, {data["triangle_count"]} треугольников')
        return 0
    print(__doc__)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
