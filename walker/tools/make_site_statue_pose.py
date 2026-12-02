#!/usr/bin/env python3
"""
Проволочная модель теннисиста в положении трофея (02.12.2026) - основа для статуи.

    make_site_statue_pose.py <out.png>          шесть видов картинкой
    make_site_statue_pose.py --html <out.html>  страница, где модель можно крутить
                                                (statue_pose_viewer.html с сеткой внутри)

Поза строится по правилам подачи правши, а не обводкой одной фотографии (фото даёт только
один ракурс, и глубину по нему не восстановить):

  - корпус боком к сетке, левым плечом вперёд; таз развёрнут меньше (HIP_FACING), плечи -
    чуть дальше бока, спина частично к сетке (SHOULDER_FACING): скручивание;
  - линия плеч наклонена (SHOULDER_TILT): левое плечо поднято вслед за рукой, правое опущено;
  - колени согнуты, таз подан вперёд к корту, спина прогнута назад («лук»);
  - левая рука вытянута почти вертикально вверх, чуть вперёд; мяч впереди передней ноги;
  - правая рука (по рисунку пользователя): плечо вниз-назад, локоть ниже плеча, предплечье
    вверх и вперёд к голове, кулак за затылком; ракетка зажата в кулаке и идёт не продолжением
    руки, а вверх и вбок над головой, струнами назад и слегка вниз;
  - передняя (левая) стопа под 45° к задней линии, задняя (правая) параллельна ей, пятка
    задней ноги приподнята.

Суставы ног - по длинам костей (бедро 21, голень 19) от таза к лодыжке: колено ставится
решением двухзвенника (IK) с направлением колена над носком.

Тело - простые формы сеткой: туловище - сечения по позвоночнику, руки и ноги - конусные
трубки, суставы и голова - эллипсоиды, ботинки - коробки, ракетка с ободом и струнами, мяч.
Шесть видов: со стороны сетки, с боковой линии, с задней линии, в три четверти спереди и
сзади, сверху.

Оси: x - к сетке (вперёд по корту), y - вдоль задней линии (грудь смотрит в -y), z - вверх;
рост около 90 единиц фигуры (человек 1,8 м), подошвы на z = 0. make_site_statue.py
поворачивает фигуру при установке на карту.
"""
import math
import sys

import numpy as np

HEIGHT = 90.0
THIGH, SHIN = 21.0, 19.0
UPPER_ARM, FOREARM = 15.5, 13.5
HIP_FACING = -55.0              # куда смотрит таз, градусы от направления на сетку (-90 - боком)
SHOULDER_FACING = -105.0        # куда смотрит грудь: дальше бока, спина частично к сетке
SHOULDER_TILT = 28.0            # левое плечо выше правого
SHOULDER_HALF = 10.5
HIP_HALF = 6.5
PELVIS = np.array([5.0, 0.5, 37.5])            # таз подан вперёд, к передней ноге
# позвоночник от таза: прогиб назад (к -x)
SPINE = {'waist': (-1.5, 0.0, 7.0), 'chest': (-5.0, 0.0, 19.0), 'neck': (-8.5, 0.0, 30.5)}
# стопы: лодыжка, направление носка (градусы от направления на сетку), высота пятки и носка
FEET = {'l': ((9.0, -1.0, 4.2), -45.0, 1.6, 0.0), 'r': ((-10.0, 2.5, 5.0), -90.0, 3.8, 0.4)}
KNEE_HINT = {'l': (0.7, -0.7, 0.0), 'r': (0.35, -1.0, 0.0)}      # куда смотрит колено
BALL_ARM = (0.18, -0.12, 1.0)                   # левая рука: вверх, чуть вперёд
# рука с ракеткой - по рисунку пользователя (вид с боковой линии, 02.12.2026): плечо вниз-назад,
# локоть ниже плеча, предплечье вверх и вперёд к голове (в локте около 55°), кулак за затылком;
# ракетка зажата в кулаке и идёт не продолжением руки, а вверх и вбок над головой (к предплечью
# около 65°)
RACKET_UPPER_ARM = (-0.85, 0.35, -0.3)
RACKET_FOREARM = (0.45, 0.2, 0.87)
RACKET_SHAFT = (0.15, -0.9, 0.8)
RACKET_FACE = (-0.9, 0.0, -0.35)                # струны смотрят назад и слегка вниз
RACKET_GRIP_TO_THROAT, RACKET_HEAD = 12.0, 16.5
BALL = np.array([13.0, -3.0, 112.0])            # мяч впереди передней ноги, выше вытянутой руки
BASELINE_X = 13.0                               # задняя линия корта перед передней стопой


def unit(vector):
    vector = np.asarray(vector, dtype=float)
    return vector / np.linalg.norm(vector)


def facing(degrees):
    return np.array([math.cos(math.radians(degrees)), math.sin(math.radians(degrees)), 0.0])


def left_of(front):
    """левая сторона для направления взгляда front (горизонтально)"""
    return np.array([-front[1], front[0], 0.0])


def two_bone(root, target, first, second, hint):
    """средний сустав двухзвенника: длины first, second, сгиб в сторону hint"""
    root, target = np.asarray(root, float), np.asarray(target, float)
    reach = target - root
    distance = min(np.linalg.norm(reach), first + second - 1e-3)
    axis = unit(reach)
    along = (first * first - second * second + distance * distance) / (2 * distance)
    height = math.sqrt(max(first * first - along * along, 0.0))
    bend = np.asarray(hint, float) - axis * (np.asarray(hint, float) @ axis)
    return root + axis * along + unit(bend) * height


def joints():
    """{сустав: точка в единицах фигуры} и направление лица"""
    points = {'pelvis': PELVIS.copy()}
    for name, offset in SPINE.items():
        points[name] = PELVIS + np.array(offset)
    hip_left = left_of(facing(HIP_FACING))
    points['hip_l'] = PELVIS + hip_left * HIP_HALF + np.array([0, 0, -1.5])
    points['hip_r'] = PELVIS - hip_left * HIP_HALF + np.array([0, 0, -1.5])
    for side, (ankle, angle, heel_z, toe_z) in FEET.items():
        ankle = np.array(ankle)
        direction = facing(angle)
        points[f'ankle_{side}'] = ankle
        points[f'heel_{side}'] = np.array([*(ankle[:2] - direction[:2] * 4.0), heel_z])
        points[f'toe_{side}'] = np.array([*(ankle[:2] + direction[:2] * 10.0), toe_z])
        points[f'knee_{side}'] = two_bone(points[f'hip_{side}'], ankle, THIGH, SHIN, KNEE_HINT[side])
    # плечи: грудь дальше бока, линия плеч наклонена
    shoulder_left = left_of(facing(SHOULDER_FACING))
    tilted = unit(shoulder_left * math.cos(math.radians(SHOULDER_TILT)) + np.array([0, 0, math.sin(math.radians(SHOULDER_TILT))]))
    middle = points['neck'] + np.array([0, 0, -2.0])
    points['shoulder_l'] = middle + tilted * SHOULDER_HALF
    points['shoulder_r'] = middle - tilted * SHOULDER_HALF
    # рука с мячом
    arm = unit(BALL_ARM)
    points['elbow_l'] = points['shoulder_l'] + arm * UPPER_ARM
    points['wrist_l'] = points['elbow_l'] + arm * FOREARM
    points['hand_l'] = points['wrist_l'] + arm * 8.0
    # рука с ракеткой
    points['elbow_r'] = points['shoulder_r'] + unit(RACKET_UPPER_ARM) * UPPER_ARM
    points['wrist_r'] = points['elbow_r'] + unit(RACKET_FOREARM) * FOREARM
    shaft = unit(RACKET_SHAFT)
    points['grip'] = points['wrist_r'] + unit(RACKET_FOREARM) * 2.4          # кулак за запястьем
    points['racket_butt'] = points['grip'] - shaft * 2.6                       # торец ручки выходит из кулака
    points['racket_throat'] = points['grip'] + shaft * RACKET_GRIP_TO_THROAT
    points['racket_low'] = points['racket_throat'] + shaft * 2.5
    points['racket_top'] = points['racket_low'] + shaft * RACKET_HEAD
    # голова: на шее, взгляд на мяч (наполовину - туда, куда смотрит грудь)
    points['head'] = points['neck'] + np.array([-1.0, 0.0, 9.0])
    face = unit(unit(BALL - points['head']) + 0.7 * facing(SHOULDER_FACING))
    return points, face


# ---------------------------------------------------------------- сетка из простых форм

AXES = [np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])]


def perpendicular(direction):
    helper = np.array([0, 0, 1.0]) if abs(direction[2]) < 0.9 else np.array([1.0, 0, 0])
    first = unit(np.cross(direction, helper))
    return first, np.cross(direction, first)


class Model:
    def __init__(self):
        self.quads = []         # (точки, группа)

    def ring_band(self, rings, group, closed=True):
        """полосы граней между соседними кольцами (кольца - списки точек одинаковой длины)"""
        for first, second in zip(rings, rings[1:]):
            count = len(first)
            for index in range(count if closed else count - 1):
                following = (index + 1) % count
                self.quads.append((np.array([first[index], first[following], second[following], second[index]]), group))

    def tube(self, points, radii, group, sides=10, steps=3):
        """конусная трубка по ломаной: radii - радиус в каждой точке"""
        rings = []
        for index in range(len(points) - 1):
            start, end = np.asarray(points[index], float), np.asarray(points[index + 1], float)
            side_a, side_b = perpendicular(unit(end - start))
            for step in range(steps + 1):
                if index > 0 and step == 0:
                    continue
                share = step / steps
                center = start + (end - start) * share
                radius = radii[index] + (radii[index + 1] - radii[index]) * share
                rings.append([center + radius * (np.cos(angle) * side_a + np.sin(angle) * side_b)
                              for angle in np.linspace(0, 2 * np.pi, sides, endpoint=False)])
        self.ring_band(rings, group)

    def ellipsoid(self, center, axes, radii, group, latitudes=8, longitudes=12):
        """axes - три единичные оси (третья - полярная)"""
        center = np.asarray(center, float)
        rings = []
        for latitude in np.linspace(-np.pi / 2, np.pi / 2, latitudes + 1):
            rings.append([center + radii[0] * np.cos(latitude) * np.cos(longitude) * axes[0]
                          + radii[1] * np.cos(latitude) * np.sin(longitude) * axes[1]
                          + radii[2] * np.sin(latitude) * axes[2]
                          for longitude in np.linspace(0, 2 * np.pi, longitudes, endpoint=False)])
        self.ring_band(rings, group)

    def block(self, start, end, up, width, height, group, taper=1.0):
        """коробка от start до end (ось), up - направление верха; сечение width × height,
        у конца ширина и высота умножены на taper"""
        start, end = np.asarray(start, float), np.asarray(end, float)
        along = unit(end - start)
        side = unit(np.cross(up, along))
        top = np.cross(along, side)
        corners = []
        for center, scale in ((start, 1.0), (end, taper)):
            half_width, half_height = width * scale / 2, height * scale / 2
            corners.append([center + side * sign_side * half_width + top * sign_top * half_height
                            for sign_side, sign_top in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
        self.ring_band(corners, group)
        self.quads.append((np.array(corners[0][::-1]), group))
        self.quads.append((np.array(corners[1]), group))

    def loft(self, sections, group, sides=16):
        """туловище: сечения (центр, поперечная ось, ось вперёд, полуширина, полуглубина);
        сечение - скруглённый прямоугольник"""
        rings = []
        for center, lateral, forward, half_width, half_depth in sections:
            ring = []
            for angle in np.linspace(0, 2 * np.pi, sides, endpoint=False):
                cos_value, sin_value = np.cos(angle), np.sin(angle)
                ring.append(np.asarray(center) + lateral * half_width * np.sign(cos_value) * abs(cos_value) ** 0.7
                            + forward * half_depth * np.sign(sin_value) * abs(sin_value) ** 0.8)
            rings.append(ring)
        self.ring_band(rings, group)
        for ring in (rings[0][::-1], rings[-1]):
            middle = np.mean(ring, axis=0)
            for index in range(len(ring)):
                self.quads.append((np.array([middle, ring[index], ring[(index + 1) % len(ring)], middle]), group))


def build():
    points, face = joints()
    model = Model()
    # ---- туловище: от таза до плеч, поперечная ось поворачивается от линии бёдер к линии плеч
    hips_axis = unit(points['hip_l'] - points['hip_r'])
    shoulder_axis = unit(points['shoulder_l'] - points['shoulder_r'])
    shoulder_mid = (points['shoulder_l'] + points['shoulder_r']) / 2
    spine = [points['pelvis'] + np.array([0, 0, -4.0]), points['pelvis'], points['waist'],
             (points['waist'] + points['chest']) / 2, points['chest'], shoulder_mid + np.array([0, 0, -2.5]),
             shoulder_mid + (points['neck'] - shoulder_mid) * 0.55 + np.array([0, 0, 2.0])]
    shares = [0.0, 0.0, 0.2, 0.5, 0.8, 1.0, 1.0]
    sizes = [(7.5, 5.2), (9.0, 5.8), (7.6, 5.0), (8.6, 5.6), (10.0, 6.2), (10.6, 5.4), (5.0, 3.6)]
    sections = []
    for index, (center, share, (half_width, half_depth)) in enumerate(zip(spine, shares, sizes)):
        lateral = unit(hips_axis * (1 - share) + shoulder_axis * share)
        up = unit(spine[min(index + 1, len(spine) - 1)] - spine[max(index - 1, 0)])
        forward = unit(np.cross(lateral, up))
        lateral = unit(np.cross(up, forward))
        sections.append((center, lateral, forward, half_width, half_depth))
    model.loft(sections, 'torso')
    # ---- шея и голова: лицо к мячу
    model.tube([points['neck'] + np.array([0, 0, -1.0]), points['head'] + np.array([0, 0, -3.0])], [2.7, 2.4], 'head')
    head_up = unit(np.array([0, 0, 1.0]) - face * face[2])
    head_side = np.cross(head_up, face)
    model.ellipsoid(points['head'] + head_up * 0.6, [face, head_side, head_up], [4.9, 4.3, 5.9], 'head')
    model.block(points['head'] + face * 4.3, points['head'] + face * 6.0, head_up, 1.2, 2.2, 'head', 0.6)     # нос
    # ---- руки
    for side, group in (('l', 'arm_ball'), ('r', 'arm_racket')):
        shoulder, elbow, wrist = points[f'shoulder_{side}'], points[f'elbow_{side}'], points[f'wrist_{side}']
        model.ellipsoid(shoulder, AXES, [3.4, 3.6, 3.4], group, 6, 10)
        model.tube([shoulder, elbow], [3.0, 2.2], group)
        model.ellipsoid(elbow, AXES, [2.2, 2.2, 2.2], group, 6, 10)
        model.tube([elbow, wrist], [2.3, 1.5], group)
    # кисть с мячом раскрыта (пальцы вверх, ладонь к мячу), кисть с ракеткой - кулак на ручке
    model.block(points['wrist_l'], points['hand_l'], facing(SHOULDER_FACING), 3.4, 1.4, 'arm_ball', 0.8)
    model.ellipsoid(points['grip'], AXES, [2.0, 2.0, 2.2], 'arm_racket', 6, 10)
    # ---- ноги
    for side in ('l', 'r'):
        hip, knee, ankle = points[f'hip_{side}'], points[f'knee_{side}'], points[f'ankle_{side}']
        model.tube([hip, knee], [5.2, 3.4], 'legs')
        model.ellipsoid(knee, AXES, [3.3, 3.2, 3.3], 'legs', 6, 10)
        model.tube([knee, ankle], [3.4, 1.9], 'legs')
        model.ellipsoid(ankle, AXES, [2.1, 2.1, 2.1], 'legs', 6, 10)
        heel, toe = points[f'heel_{side}'], points[f'toe_{side}']
        model.block(heel + np.array([0, 0, 2.6]), toe + np.array([0, 0, 2.0]), np.array([0, 0, 1.0]), 4.4, 5.0, 'shoes', 0.7)
    # ---- ракетка: ручка, горло, обод, струны
    model.tube([points['racket_butt'], points['racket_throat']], [0.9, 0.7], 'racket', 8, 2)
    low, top = points['racket_low'], points['racket_top']
    along = unit(top - low)
    normal = unit(np.asarray(RACKET_FACE) - along * (np.asarray(RACKET_FACE) @ along))
    across = np.cross(normal, along)
    center = (low + top) / 2
    half_length, half_width = np.linalg.norm(top - low) / 2, np.linalg.norm(top - low) * 0.39
    rim = [center + along * np.cos(angle) * half_length + across * np.sin(angle) * half_width
           for angle in np.linspace(0, 2 * np.pi, 33)]
    model.tube(rim, [0.55] * len(rim), 'racket', 6, 1)
    for side in (-1, 1):
        model.tube([points['racket_throat'], center - along * half_length * 0.86 + across * side * half_width * 0.5], [0.5, 0.5], 'racket', 6, 1)
    strings = []
    for row in np.linspace(-0.92, 0.92, 9):
        span = np.sqrt(1 - row * row)
        strings.append([center + along * row * half_length + across * column * span * half_width * 0.94
                        for column in np.linspace(-1, 1, 7)])
    model.ring_band(strings, 'strings', closed=False)
    model.ellipsoid(BALL, AXES, [1.7, 1.7, 1.7], 'ball', 6, 10)
    return points, model


# ---------------------------------------------------------------- виды

COLOURS = {'torso': (40, 80, 150), 'head': (190, 40, 40), 'arm_ball': (60, 120, 40), 'arm_racket': (200, 110, 0),
           'legs': (90, 70, 150), 'shoes': (60, 60, 60), 'racket': (30, 30, 30), 'strings': (110, 110, 110),
           'ball': (170, 170, 0)}


def camera(direction, perspective=None):
    """direction - откуда смотрим (от фигуры к камере); возвращает функцию точка -> (x, y, глубина)"""
    back = unit(direction)
    right = unit(np.cross([0, 0, 1.0], back)) if abs(back[2]) < 0.99 else np.array([0, 1.0, 0])
    up = np.cross(back, right)
    target = np.array([0, 0, 50.0])

    def project(point):
        relative = np.asarray(point, float) - target
        depth = relative @ back
        factor = perspective / (perspective - depth) if perspective else 1.0
        return relative @ right * factor, relative @ up * factor + 50, depth
    return project


def draw(axis, model, project):
    from matplotlib.collections import PolyCollection
    polygons, depths, faces, edges = [], [], [], []
    for corners, group in model.quads:
        projected = [project(point) for point in corners]
        polygons.append([(x_value, y_value) for x_value, y_value, _ in projected])
        depths.append(np.mean([depth for _, _, depth in projected]))
        colour = np.array(COLOURS[group]) / 255
        faces.append(tuple(1 - (1 - colour) * 0.22))
        edges.append(tuple(colour))
    order = np.argsort(depths)
    collection = PolyCollection([polygons[index] for index in order], facecolors=[faces[index] for index in order],
                                edgecolors=[edges[index] for index in order], linewidths=0.55)
    axis.add_collection(collection)
    # задняя линия корта и стрелка к сетке на земле
    for start, end, style in (((BASELINE_X, -35, 0), (BASELINE_X, 35, 0), '-'), ((BASELINE_X + 4, 0, 0), (BASELINE_X + 22, 0, 0), '-')):
        first, second = project(start), project(end)
        axis.plot([first[0], second[0]], [first[1], second[1]], style, color='#2e8b57', lw=2)
    tip = project((BASELINE_X + 24, 0, 0))
    axis.annotate('к сетке', (tip[0], tip[1]), fontsize=9, color='#2e8b57')
    axis.autoscale_view()


def preview(out_path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    points, model = build()
    figure, axes = plt.subplots(2, 3, figsize=(18, 16))
    views = [('со стороны сетки', camera([1.0, 0, 0])), ('с боковой линии (грудь к зрителю)', camera([0, -1.0, 0])),
             ('с задней линии', camera([-1.0, 0, 0])), ('в три четверти спереди', camera([1.0, -1.0, 0.35], 260)),
             ('в три четверти сзади-справа', camera([-1.0, -0.55, 0.3], 260)), ('сверху', camera([0.001, 0, 1.0]))]
    for axis, (title, project) in zip(axes.ravel(), views):
        draw(axis, model, project)
        axis.set_aspect('equal')
        axis.set_title(title)
        axis.grid(alpha=0.25)
        axis.tick_params(labelsize=7)
    figure.tight_layout()
    figure.savefig(out_path, dpi=80)
    return points


def export(path):
    """сетка для страницы просмотра: {"colours": {группа: [r, g, b]}, "quads": [[группа, 12 координат]]}"""
    import json
    _, model = build()
    groups = list(COLOURS)
    quads = [[groups.index(group)] + [round(float(value), 2) for value in corners.ravel()] for corners, group in model.quads]
    with open(path, 'w') as handle:
        json.dump({'groups': groups, 'colours': [COLOURS[group] for group in groups], 'quads': quads}, handle, separators=(',', ':'))
    return len(quads)


def angle(first, second):
    return math.degrees(math.acos(np.clip(unit(first) @ unit(second), -1, 1)))


if __name__ == '__main__':
    if sys.argv[1] == '--json':
        print('quads', export(sys.argv[2]))
        sys.exit(0)
    if sys.argv[1] == '--html':
        # страница просмотра: statue_pose_viewer.html с вставленной сеткой
        import os, tempfile
        mesh_path = os.path.join(tempfile.mkdtemp(), 'pose.json')
        print('quads', export(mesh_path))
        template = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'statue_pose_viewer.html'), encoding='utf-8').read()
        with open(sys.argv[2], 'w', encoding='utf-8') as handle:
            handle.write(template.replace('/*DATA*/null', open(mesh_path).read()))
        sys.exit(0)
    points = preview(sys.argv[1])
    print('локоть (между плечом и предплечьем):', round(180 - angle(RACKET_UPPER_ARM, RACKET_FOREARM)), '°')
    print('ракетка к предплечью:', round(angle(RACKET_FOREARM, RACKET_SHAFT)), '°')
    for name in ('wrist_r', 'grip', 'racket_butt', 'racket_top', 'head'):
        print(f'{name:14s} {points[name].round(1)}')
