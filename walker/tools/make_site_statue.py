#!/usr/bin/env python3
"""
Бронзовые статуи теннисиста для «Стройки» (01.12.2026; с 02.12.2026 - малая статуя и гигант по
частям). Своя фигура (вымышленный спортсмен), не копия чьего-либо памятника.

    make_site_statue.py <папка данных>         -> models/sitestatue/*.glb, раскладка
                                                statue_layout.json (столкновения слоями, низ и
                                                верх, стропы таза) и пустой
                                                scripts/walker_site_statue.shader (запекание
                                                bake_weapons.py, как у техники)
    make_site_statue.py --preview <png> [имена]  виды каждой модели и общий лист

Модели (MODELS): athlete - малая статуя целиком с плитой (SMALL = 0,75 от прежней, четыре на
углах постамента); giant_legs, giant_pelvis, giant_torso, giant_head, giant_arm_l, giant_arm_r
(с ракеткой) - гигант (GIANT = 2 от прежней) по частям: поле операций своих частей тела,
обрезанное плоскостями по суставам; торс, голова и руки повёрнуты лёжа (на площадках команд).

Поза - положение трофея из кинематической модели тела (human_kinematics.py, trophy_pose();
с 02.12.2026 широкая стойка: между ногами гиганта проходит робот). Суставы, оси сегментов и
ракетка берутся оттуда при росте 90; фигура повёрнута грудью в +x, середина опоры - в начале
координат. Игра увеличивает модели в q3_scale раз (asset.extras.q3_scale): 1,35 малая, 3,6 гигант.

Форма тела - одно гладкое тело: поле расстояний из эллипсоидов и конических капсул, сглаженное
объединение, поверхность - marching cubes (skimage), упрощение (meshoptimizer), нормали - по
градиенту поля. Ракетка - отдельная сетка (обод, горло, ручка, струны тонкими стержнями).
Материал 'bronze' (bake_weapons.py: металл, износ 0).
"""
import json
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

VOXEL = 0.5             # мелкая сетка у поверхности (1 см при росте 1,8 м); 02.12.2026: было 0,25 - части гиганта и
                        # малая статуя по 16-40 тыс. треугольников, упрощение не сильнее прежнего; делит COARSE нацело
SMOOTH = 2.2                    # радиус сглаживания стыков, единицы фигуры
HEAD_SMOOTH = 0.8               # голова к шее и плечам - меньше: иначе тонет в плече
TRIANGLES = 90000       # загрузчик игры: поверхности по 499 треугольников, не больше 256
SCALE = 1.8                     # во сколько раз игра увеличивает фигуру (q3_scale)
FOLDER = 'models/sitestatue'
# ---------------------------------------------------------------- поле расстояний

def round_cone(points, start, end, radius_start, radius_end):
    """коническая капсула от start (радиус radius_start) до end"""
    start = np.asarray(start, dtype=float)
    axis = np.asarray(end, dtype=float) - start
    length2 = axis @ axis
    share = np.clip(((points - start) @ axis) / length2, 0, 1)
    nearest = start + share[:, None] * axis
    return np.linalg.norm(points - nearest, axis=1) - (radius_start + (radius_end - radius_start) * share)


def box(points, x0, y0, z0, x1, y1, z1, rounding=0.6):
    center = np.array([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2])
    half = np.array([(x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2]) - rounding
    q = np.abs(points - center) - half
    return np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(axis=1), 0) - rounding


def smooth_union(first, second, k=SMOOTH):
    h = np.clip(0.5 + 0.5 * (second - first) / k, 0, 1)
    return second * (1 - h) + first * h - k * h * (1 - h)


# ---------------------------------------------------------------- фигура

def unit(vector):
    vector = np.asarray(vector, dtype=float)
    return vector / np.linalg.norm(vector)


def frame(up, forward):
    """оси (вперёд, вбок, вверх): up - главная ось, forward - приблизительное направление вперёд"""
    up = unit(up)
    forward = unit(np.asarray(forward, dtype=float) - up * (np.dot(forward, up)))
    return forward, np.cross(up, forward), up


def oriented(points, center, radii, axes):
    """эллипсоид в осях axes = (вперёд, вбок, вверх), radii - по этим осям"""
    offset = points - np.asarray(center, dtype=float)
    local = np.stack([offset @ axis for axis in axes], axis=1) / np.asarray(radii, dtype=float)
    return (np.linalg.norm(local, axis=1) - 1.0) * min(radii)


def oriented_box(points, center, half, axes, rounding):
    """скруглённый брус в осях axes (вперёд, вбок, вверх), half - полуразмеры по этим осям"""
    offset = points - np.asarray(center, dtype=float)
    local = np.abs(np.stack([offset @ axis for axis in axes], axis=1)) - (np.asarray(half, dtype=float) - rounding)
    return np.linalg.norm(np.maximum(local, 0), axis=1) + np.minimum(local.max(axis=1), 0) - rounding


def mix(first, second, share):
    return np.add(first, np.subtract(second, first) * share)


FIGURE_HEIGHT = 90.0


def kinematic_figure():
    """суставы, оси сегментов и ракетка из положения трофея (human_kinematics), повёрнутые
    грудью в +x, середина опоры - в начале координат"""
    import human_kinematics as hk
    pose, report, _, ball = hk.trophy_pose(FIGURE_HEIGHT)
    frames, world, _ = hk.forward(pose, FIGURE_HEIGHT)
    chest = frames['thorax'][0] @ np.array([1.0, 0, 0])
    turn = -math.atan2(chest[1], chest[0])
    rotation = np.array([[math.cos(turn), -math.sin(turn), 0], [math.sin(turn), math.cos(turn), 0], [0, 0, 1]])
    support = hk.support_centre(world)
    shift = np.array([support[0], support[1], 0.0])
    points = {name: rotation @ (position - shift) for name, position in world.items()}
    axes = {name: rotation @ frame[0] for name, frame in frames.items()}
    stick = hk.racket(frames, world, FIGURE_HEIGHT)
    stick = {key: (rotation @ value if key in ('along', 'face') else rotation @ (value - shift)) for key, value in stick.items()}
    stick.update(head=hk.RACKET['head'] * FIGURE_HEIGHT, width=hk.RACKET['head_width'] * FIGURE_HEIGHT)
    return points, axes, stick, pose, report


POINTS, AXES, RACKET, POSE, REPORT = kinematic_figure()
DRILLIS_LENGTHS = {key: value * FIGURE_HEIGHT for key, value in {'upper_arm': 0.186, 'forearm': 0.146, 'hand': 0.108,
                                                                 'thigh': 0.245, 'shank': 0.246}.items()}
PELVIS, NECK = POINTS['pelvis'], POINTS['neck']
SHOULDER_L, SHOULDER_R = POINTS['shoulder_l'], POINTS['shoulder_r']
HEAD_AXES = tuple(AXES['head'][:, index] for index in range(3))       # вперёд (лицо), влево, вверх
FACE = HEAD_AXES[0]
HEAD = POINTS['vertex'] + AXES['head'] @ np.array([0.012, 0, -0.068]) * FIGURE_HEIGHT
ARM_L = [POINTS['shoulder_l'], POINTS['elbow_l'], POINTS['wrist_l'],
         POINTS['wrist_l'] + (POINTS['fingertip_l'] - POINTS['wrist_l']) * 0.45, POINTS['fingertip_l']]
ARM_R = [POINTS['shoulder_r'], POINTS['elbow_r'], POINTS['wrist_r'], RACKET['fist']]
RACKET_DIRECTION = RACKET['along']


def leg(side):
    """бедро, колено, лодыжка, пятка и носок; пятка и носок подняты на радиус ступни (подошва
    на плите)"""
    up = AXES[f'foot_{side}'] @ np.array([0, 0, 1.0])
    return [POINTS[f'hip_{side}'], POINTS[f'knee_{side}'], POINTS[f'ankle_{side}'],
            POINTS[f'heel_{side}'] + up * 2.3, POINTS[f'toe_tip_{side}'] + up * 2.0]


LEG_L, LEG_R = leg('l'), leg('r')


def bounds(names, margin):
    stack = np.array([POINTS[name] for name in names])
    return stack.min(axis=0) - margin, stack.max(axis=0) + margin


_feet = ['heel_l', 'toe_tip_l', 'ankle_l', 'heel_r', 'toe_tip_r', 'ankle_r']
_low, _high = bounds(_feet, 6.0)
BASE = (math.floor(_low[0]), math.floor(_low[1]), -5.0, math.ceil(_high[0]), math.ceil(_high[1]), 0.0)   # бронзовая плита: x0 y0 z0 x1 y1 z1
# столкновения в единицах фигуры: x0 y0 x1 y1 z0 z1 (плита, ноги с тазом, корпус, голова);
# поднятые руки и ракетка - без столкновений
_legs = bounds(_feet + ['hip_l', 'hip_r', 'knee_l', 'knee_r'], 5.0)
_trunk = bounds(['pelvis', 'lumbar', 'thoracic', 'neck', 'shoulder_l', 'shoulder_r'], 6.0)
_head_low, _head_high = HEAD - 5.5, HEAD + 5.5
COLLISION = [(BASE[0], BASE[1], BASE[3], BASE[4], -5, 0),
             (round(_legs[0][0]), round(_legs[0][1]), round(_legs[1][0]), round(_legs[1][1]), 0, round(PELVIS[2] + 4)),
             (round(_trunk[0][0]), round(_trunk[0][1]), round(_trunk[1][0]), round(_trunk[1][1]), round(PELVIS[2] + 4), round(NECK[2])),
             (round(_head_low[0]), round(_head_low[1]), round(_head_high[0]), round(_head_high[1]), round(NECK[2]), round(_head_high[2]))]
# точки строп крана: под мышками (ниже плеча на 7, на 2 ближе к середине груди)
_chest_middle = (SHOULDER_L + SHOULDER_R) / 2
SLINGS = [tuple(np.round(shoulder - np.array([0, 0, 7.0]) + (_chest_middle - shoulder) * np.array([1, 1, 0]) * (2.0 / np.linalg.norm((_chest_middle - shoulder)[:2])), 1))
          for shoulder in (SHOULDER_L, SHOULDER_R)]
TOP = float(max(POINTS['fingertip_l'][2], RACKET['tip'][2]))      # верх фигуры (рука или ракетка)


# ---------------------------------------------------------------- лепка (03.12.2026)
#
# Тело лепится в осях сегментов кинематической модели (AXES: вперёд, влево, вверх в нулевой
# позе; конечности в нулевой позе висят вниз - по -z), поэтому мышцы и черты лица идут за позой.
# Операции по порядку: гладкое объединение (радиус k - чем меньше, тем резче граница), гладкое
# вычитание (впадины: глазницы, пупок, желобки), пересечение (волосы до линии роста), одежда и
# плита - обычным объединением (край читается). У каждой операции ограничивающий шар: на точках
# дальше него она не считается (поле там не меняется, если запас больше k).

SEGMENT_ORIGIN = {'pelvis': 'pelvis', 'abdomen': 'lumbar', 'thorax': 'thoracic', 'neck': 'neck', 'head': 'head'}
for _side in ('l', 'r'):
    SEGMENT_ORIGIN.update({f'upper_arm_{_side}': f'shoulder_{_side}', f'forearm_{_side}': f'elbow_{_side}',
                           f'hand_{_side}': f'wrist_{_side}', f'thigh_{_side}': f'hip_{_side}', f'shank_{_side}': f'knee_{_side}',
                           f'foot_{_side}': f'ankle_{_side}', f'toes_{_side}': f'toes_{_side}'})


def at(segment, offset):
    """точка в осях сегмента (смещение от его сустава, нулевая поза) - в координаты фигуры"""
    return POINTS[SEGMENT_ORIGIN[segment]] + AXES[segment] @ np.asarray(offset, dtype=float)


def axes_of(segment):
    rotation = AXES[segment]
    return rotation[:, 0], rotation[:, 1], rotation[:, 2]


def smooth_subtract(field, cut, k):
    h = np.clip(0.5 - 0.5 * (field + cut) / k, 0, 1)
    return field * (1 - h) - cut * h + k * h * (1 - h)


class Sculpt:
    """список операций лепки: (вид, k, функция расстояния, центр, радиус охвата)"""
    def __init__(self):
        self.operations = []
        self.part = 'trunk'         # часть тела текущих операций (PARTS: куда идёт при разрезе гиганта)

    def add(self, kind, k, function, centre, reach):
        self.operations.append((kind, k, function, np.asarray(centre, dtype=float), float(reach), self.part))

    def ellipsoid(self, segment, offset, radii, k=1.0, kind='union'):
        centre, axes = at(segment, offset), axes_of(segment)
        self.add(kind, k, lambda points, centre=centre, axes=axes, radii=radii: oriented(points, centre, radii, axes), centre, max(radii))

    def sphere(self, centre, radius, k=1.0, kind='union'):
        centre = np.asarray(centre, dtype=float)
        self.add(kind, k, lambda points, centre=centre, radius=radius: np.linalg.norm(points - centre, axis=1) - radius, centre, radius)

    def cone(self, start, end, radius_start, radius_end, k=1.0, kind='union'):
        start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
        self.add(kind, k, lambda points, start=start, end=end: round_cone(points, start, end, radius_start, radius_end),
                 (start + end) / 2, np.linalg.norm(end - start) / 2 + max(radius_start, radius_end))

    def chain(self, points, radii, k=1.0, kind='union'):
        for index in range(len(points) - 1):
            self.cone(points[index], points[index + 1], radii[index], radii[index + 1], k, kind)

    def block(self, segment, offset, half, rounding, k=1.0, kind='union'):
        centre, axes = at(segment, offset), axes_of(segment)
        self.add(kind, k, lambda points, centre=centre, axes=axes: oriented_box(points, centre, half, axes, rounding),
                 centre, float(np.linalg.norm(half)))

    def skin(self, segment, local, direction):
        """точка на текущей поверхности: луч из local + 20*direction внутрь (оси сегмента)"""
        direction = unit(np.asarray(direction, dtype=float))
        steps = np.linspace(20.0, -6.0, 521)
        line = at(segment, local) + np.outer(steps, AXES[segment] @ direction)
        field = self.evaluate(line.copy())
        inside = np.nonzero(field < 0)[0]
        assert len(inside), f'луч не дошёл до поверхности: {segment} {local}'
        first = inside[0]
        share = field[first - 1] / (field[first - 1] - field[first])
        return line[first - 1] + (line[first] - line[first - 1]) * share

    def muscle(self, segment, local, direction, radii, rise, k=0.8):
        """эллипсоид на коже: оси сегмента, выступает на rise над поверхностью по direction
        (radii - по осям сегмента; выступ считается по радиусу вдоль direction)"""
        direction = unit(np.asarray(direction, dtype=float))
        radius_along = 1.0 / np.linalg.norm(direction / np.asarray(radii, dtype=float))
        centre = self.skin(segment, local, direction) - AXES[segment] @ direction * (radius_along - rise)
        axes = axes_of(segment)
        self.add('union', k, lambda points, centre=centre, axes=axes, radii=radii: oriented(points, centre, radii, axes),
                 centre, max(radii))

    def groove(self, segment, locals_, direction, radius, depth, k=0.4):
        """желобок по коже: цепочка капсул, утопленных на depth (вычитание)"""
        points = [self.skin(segment, local, direction) - AXES[segment] @ unit(np.asarray(direction, float)) * (radius - depth)
                  for local in locals_]
        for index in range(len(points) - 1):
            self.cone(points[index], points[index + 1], radius, radius, k, 'subtract')

    def evaluate(self, points, field=None, margin=None, parts=None):
        """поле в точках; field - начальное значение (для уточнения у поверхности); parts -
        только операции этих частей тела"""
        if field is None:
            field = np.full(len(points), 1e3)
        for kind, k, function, centre, reach, part in self.operations:
            if parts is not None and part not in parts:
                continue
            limit = reach + (margin if margin is not None else 1e9)
            near = np.all(np.abs(points - centre) < limit, axis=1)
            if not near.any():
                continue
            index = np.nonzero(near)[0]
            value = function(points[index])
            current = field[index]
            if kind == 'union':
                field[index] = smooth_union(current, value, k)
            elif kind == 'subtract':
                field[index] = smooth_subtract(current, value, k)
            elif kind == 'intersect':
                field[index] = np.maximum(current, value)
            elif kind == 'hard':
                field[index] = np.minimum(current, value)
        return field


def hk_racket_palm():
    import human_kinematics as hk
    return hk.RACKET.get('palm', 0.0)


def sculpt():
    model = Sculpt()
    s = model
    # ---- туловище и шея: обобщённые гладкие формы без мышечного рельефа (03.12.2026)
    s.ellipsoid('thorax', (2.2, 0, 7.6), (6.2, 8.8, 9.8), 3.0)
    s.ellipsoid('thorax', (0.6, 0, 12.4), (4.8, 10.0, 4.0), 3.0)
    s.ellipsoid('abdomen', (2.2, 0, 4.8), (5.4, 7.8, 7.2), 3.0)
    s.ellipsoid('pelvis', (0.4, 0, 1.4), (5.9, 8.4, 6.2), 3.0)
    s.ellipsoid('thorax', (-2.8, 0, 10.6), (2.6, 6.8, 5.2), 3.0)
    for side, sign in (('l', 1), ('r', -1)):
        s.ellipsoid('thorax', (4.2, sign * 4.4, 9.0), (3.4, 4.6, 3.6), 2.4)          # объём груди
        s.ellipsoid('pelvis', (-3.0, sign * 3.8, -1.0), (3.6, 3.8, 4.6), 2.0)       # ягодицы под шортами
    s.part = 'neck'
    s.cone(at('neck', (1.6, 0, -1.4)), at('head', (1.4, 0, -0.8)), 3.1, 2.7, 2.0)
    s.part = 'trunk'
    for side, sign in (('l', 1), ('r', -1)):
        s.cone(at('neck', (-0.6, sign * 1.4, 0.4)), at('thorax', (-1.2, sign * 9.8, 12.6)), 2.4, 1.8, 2.4)
    # ---- голова (оси головы: вперёд - лицо, влево, вверх; от затылочного сустава)
    s.part = 'head'
    s.ellipsoid('head', (0.9, 0, 3.9), (5.0, 4.1, 4.4), 1.0)                 # череп
    s.ellipsoid('head', (3.6, 0, -0.6), (2.6, 3.3, 3.2), 0.9)                # лицевая часть
    s.ellipsoid('head', (4.7, 0, 3.4), (1.3, 3.1, 0.95), 0.5)                # надбровье
    for sign in (1, -1):
        s.sphere(at('head', (5.55, sign * 1.55, 2.15)), 0.95, 0.5, 'subtract')           # глазницы
        s.sphere(at('head', (4.7, sign * 1.55, 2.1)), 0.72, 0.2)                         # глазные яблоки
        s.ellipsoid('head', (4.3, sign * 2.55, 1.05), (1.0, 1.0, 0.7), 0.9)              # скулы
        s.ellipsoid('head', (6.25, sign * 0.62, -0.1), (0.5, 0.45, 0.42), 0.3)           # крылья носа
        s.cone(at('head', (5.2, sign * 0.7, -3.5)), at('head', (1.7, sign * 3.0, -1.6)), 0.8, 0.7, 1.1)   # челюсть
        s.ellipsoid('head', (0.4, sign * 4.15, 1.6), (1.0, 0.42, 1.6), 0.35)             # уши
    s.cone(at('head', (5.5, 0, 2.4)), at('head', (6.85, 0, 0.25)), 0.45, 0.62, 0.4)       # спинка носа
    s.sphere(at('head', (6.85, 0, 0.15)), 0.62, 0.3)                                      # кончик носа
    s.ellipsoid('head', (6.1, 0, -1.15), (0.55, 1.25, 0.42), 0.3)                         # верхняя губа
    s.ellipsoid('head', (5.95, 0, -1.78), (0.5, 1.1, 0.4), 0.3)                           # нижняя губа
    s.cone(at('head', (6.45, -1.15, -1.45)), at('head', (6.45, 1.15, -1.45)), 0.12, 0.12, 0.2, 'subtract')   # рот
    s.ellipsoid('head', (5.4, 0, -3.05), (1.05, 1.4, 1.0), 0.7)                           # подбородок
    # волосы: короткая гладкая шапка над линией роста (пересечение с полупространством)
    hair_centre, hair_axes = at('head', (0.6, 0, 4.25)), axes_of('head')
    hairline_point = at('head', (0, 0, 3.4))
    hairline_normal = unit(axes_of('head')[2] * 0.85 - axes_of('head')[0] * 0.53)

    def hair(points, centre=hair_centre, axes=hair_axes, point=hairline_point, normal=hairline_normal):
        shell = oriented(points, centre, (5.3, 4.4, 4.65), axes)
        local = points - centre
        wave = 0.0                                                             # гладкая шапка
        edge = -((points - point) @ normal)
        mixing = np.clip(0.5 + 0.5 * (edge - shell - wave) / 0.25, 0, 1)        # мягкий край волос
        return (shell + wave) * (1 - mixing) + edge * mixing + 0.25 * mixing * (1 - mixing)
    s.add('union', 0.6, hair, hair_centre, 6.0)
    # ---- руки: плечо, предплечье, кисть - гладкие объёмы
    for side, sign in (('l', 1), ('r', -1)):
        arm, fore, hand = f'upper_arm_{side}', f'forearm_{side}', f'hand_{side}'
        upper_length = DRILLIS_LENGTHS['upper_arm']
        fore_length = DRILLIS_LENGTHS['forearm']
        s.part = f'shoulder_{side}'          # плечо: у торса гиганта остаётся до среза по плечевому суставу
        s.cone(at(arm, (0, 0, 0)), at(arm, (0, 0, -upper_length)), 2.9, 2.1, 1.8)
        s.ellipsoid(arm, (0.2, sign * 0.7, -2.6), (3.8, 3.5, 5.0), 2.0)                  # плечевой пояс
        s.ellipsoid(arm, (0, 0, -8.6), (2.7, 2.5, 6.0), 1.8)                             # объём плеча
        s.part = f'arm_{side}'
        s.cone(at(fore, (0, 0, 0)), at(fore, (0, 0, -fore_length + 0.4)), 2.3, 1.4, 1.6)
        s.ellipsoid(fore, (0.2, 0, -3.6), (2.3, 2.2, 4.6), 1.6)                          # объём предплечья
        palm_side = -sign
        s.block(hand, (0, 0, -2.7), (1.9, 0.7, 2.6), 0.6, 0.6)
        s.ellipsoid(hand, (0.9, palm_side * 0.45, -2.3), (0.9, 0.7, 1.4), 0.5)
    # открытая кисть с мячом: пальцы вверх, слегка согнуты к ладони и разведены
    s.part = 'arm_l'
    hand, palm_side = 'hand_l', -1
    for position, scale in ((1.35, 1.0), (0.45, 1.08), (-0.45, 1.02), (-1.3, 0.8)):
        point = at(hand, (position, 0, -5.1))
        direction_local = np.array([position * 0.06, 0, -1.0])
        points_chain, bend = [point], 0.0
        for length, curl in ((2.0, 8), (1.3, 14), (1.0, 16)):
            bend += math.radians(curl)
            local = np.array([direction_local[0], palm_side * math.sin(bend), -math.cos(bend)])
            points_chain.append(points_chain[-1] + AXES[hand] @ (unit(local) * length * scale))
        s.chain(points_chain, [0.44 * scale, 0.4 * scale, 0.36 * scale, 0.32 * scale], 0.25)
    s.chain([at(hand, (1.6, -0.4, -1.4)), at(hand, (2.6, -1.1, -3.3)), at(hand, (3.0, -1.5, -4.9))], [0.58, 0.48, 0.42], 0.3)
    # кулак с ракеткой: пальцы обхватывают ручку (ось ручки - ось кисти x) кольцом
    s.part = 'arm_r'
    hand, palm_side = 'hand_r', 1
    grip_height = -DRILLIS_LENGTHS['hand'] * 0.40
    grip_offset = hk_racket_palm() * FIGURE_HEIGHT      # ось ручки - на ладони (human_kinematics.RACKET['palm'])
    for position, radius in ((1.35, 0.46), (0.45, 0.48), (-0.45, 0.46), (-1.25, 0.4)):
        # пальцы кольцом вокруг ручки со стороны ладони: от тыльной стороны ладони через низ ручки,
        # её наружную сторону и верх обратно к ладони; сзади пальцы закрывают ручку
        ring = []
        for angle in (-10, 60, 130, 200, 255):
            rad = math.radians(angle)
            ring.append(at(hand, (position, palm_side * (grip_offset + 1.6 * math.sin(rad)), grip_height - 1.6 * math.cos(rad))))
        s.chain(ring, [radius, radius, radius * 0.95, radius * 0.9, radius * 0.85], 0.25)
    s.chain([at(hand, (1.7, palm_side * 0.5, -1.6)), at(hand, (2.3, palm_side * 1.6, -3.0)), at(hand, (1.5, palm_side * 2.0, -4.2))],
            [0.6, 0.5, 0.44], 0.3)
    s.cone(at('forearm_r', (0, 0, -DRILLIS_LENGTHS['forearm'] + 2.6)), at('forearm_r', (0, 0, -DRILLIS_LENGTHS['forearm'] + 0.9)),
           2.05, 2.0, 0.2, 'hard')                                                        # напульсник
    # ---- ноги: бедро, колено, голень - гладкие объёмы
    s.part = 'legs'
    for side, sign in (('l', 1), ('r', -1)):
        thigh, shank = f'thigh_{side}', f'shank_{side}'
        thigh_length, shank_length = DRILLIS_LENGTHS['thigh'], DRILLIS_LENGTHS['shank']
        s.cone(at(thigh, (0, 0, 0.5)), at(thigh, (0, 0, -thigh_length)), 5.0, 3.1, 2.0)
        s.ellipsoid(thigh, (0.6, 0, -9.5), (3.8, 4.0, 9.5), 2.4)                          # объём бедра
        s.ellipsoid(thigh, (0.6, 0, -thigh_length + 0.2), (2.8, 3.1, 2.8), 1.6)           # колено
        s.cone(at(shank, (0, 0, 0)), at(shank, (0, 0, -shank_length + 0.6)), 3.0, 1.5, 1.6)
        s.ellipsoid(shank, (-1.0, 0, -7.5), (2.6, 2.5, 6.5), 2.0)                         # икра
        s.sphere(at(shank, (0, 0, -shank_length + 0.6)), 1.6, 1.0)                         # лодыжка
    model.body_end = len(model.operations)
    # ---- одежда и обувь: обычное объединение, край читается
    s.part = 'shorts'
    s.block('pelvis', (0.2, 0, -0.4), (6.4, 8.8, 4.9), 4.2, 0.0, 'hard')                  # шорты
    # пояса шорт нет (02.12.2026): оболочка 0,35 тоньше шага сетки - ступенчатые чёрные полоски на поясе
    # шнурка шорт нет (02.12.2026): стержни 0,2 тоньше шага сетки (0,25) - рваные треугольники,
    # на статуе чёрные полоски на поясе
    for side in ('l', 'r'):
        s.part = 'shorts_legs'
        s.cone(at(f'thigh_{side}', (0, 0, 1.0)), at(f'thigh_{side}', (0.4, 0, -9.0)), 6.1, 5.8, 0.0, 'hard')        # штанины
        s.part = 'shoes'
        foot = f'foot_{side}'
        s.block(foot, (3.7, 0, -3.0), (7.4, 2.35, 0.55), 0.45, 0.0, 'hard')              # подошва
        s.block(foot, (7.0, 0, -3.0), (3.5, 2.6, 0.55), 0.45, 0.0, 'hard')
        s.ellipsoid(foot, (3.2, 0, -1.7), (6.6, 2.3, 1.9), 0.0, 'hard')                  # верх кроссовки
        s.ellipsoid(foot, (-1.5, 0, -1.4), (2.0, 2.15, 2.2), 0.0, 'hard')                # задник
        s.ellipsoid(foot, (8.0, 0, -2.25), (2.6, 2.35, 1.25), 0.0, 'hard')               # носок
        s.ellipsoid(foot, (0.2, 0, 0.4), (2.4, 2.2, 1.0), 0.0, 'hard')                   # мягкий край у лодыжки
        for along in (1.4, 2.4, 3.4, 4.4, 5.4):
            top = 0.3 - (along - 1.0) * 0.36
            s.cone(at(foot, (along, -0.9, top)), at(foot, (along, 0.9, top)), 0.2, 0.2, 0.0, 'hard')   # шнурки
    plate = BASE
    s.part = 'plate'
    s.add('hard', 0.0, lambda points: box(points, *plate), ((plate[0] + plate[3]) / 2, (plate[1] + plate[4]) / 2, -2.5),
          max(plate[3] - plate[0], plate[4] - plate[1]) / 2 + 3)
    return model


def body(points):
    return SCULPT.evaluate(points)


def racket_mesh():
    """ракетка: обод (овал 16,6 × 13 сечением 0,8), горло, ручка с торцом, струны"""
    import make_robots as mr
    part = mr.Part()
    fist = np.asarray(RACKET['fist'], dtype=float)
    along = RACKET_DIRECTION
    face = unit(RACKET['face'] - along * (RACKET['face'] @ along))   # струны - по ладони
    across = np.cross(face, along)
    butt = RACKET['butt']
    shaft_top = RACKET['throat']
    mr.cylinder(part, 'bronze', butt - along * 0.6, butt, 1.25, 10)
    mr.cylinder(part, 'bronze', butt, fist + along * 5.0, 1.05, 8)
    mr.cylinder(part, 'bronze', fist + along * 5.0, shaft_top, 1.05, 8, 0.8)
    center = RACKET['centre']
    half_along, half_across, tube = RACKET['head'] / 2, RACKET['width'] / 2, 0.8
    segments, sides = 56, 8
    positions, normals, faces = [], [], []
    for index in range(segments):
        angle = 2 * math.pi * index / segments
        point = center + along * half_along * math.cos(angle) + across * half_across * math.sin(angle)
        outward = unit(along * math.cos(angle) / half_along + across * math.sin(angle) / half_across)
        for step in range(sides):
            turn = 2 * math.pi * step / sides
            direction = outward * math.cos(turn) + face * math.sin(turn)
            positions.append(point + direction * tube)
            normals.append(direction)
    for index in range(segments):
        for step in range(sides):
            first = index * sides + step
            second = ((index + 1) % segments) * sides + step
            first_next = index * sides + (step + 1) % sides
            second_next = ((index + 1) % segments) * sides + (step + 1) % sides
            faces += [(first, second, second_next), (first, second_next, first_next)]
    positions, normals, faces = np.array(positions), np.array(normals), np.array(faces)
    triangle = positions[faces[0]]
    if np.dot(np.cross(triangle[1] - triangle[0], triangle[2] - triangle[0]), normals[faces[0][0]]) < 0:
        faces = faces[:, ::-1]
    part.add('bronze', positions, normals, positions[:, [0, 2]] / 32.0, faces)
    # горло: от ручки к ободу двумя ветвями
    for sign in (-1, 1):
        angle = math.pi + sign * 0.62
        rim = center + along * half_along * math.cos(angle) + across * half_across * math.sin(angle)
        mr.cylinder(part, 'bronze', shaft_top, rim, 0.75, 6)
    # струны: продольные и поперечные стержни внутри обода
    inner_along, inner_across = half_along - tube * 0.6, half_across - tube * 0.6
    for offset in np.arange(-5.6, 5.7, 1.4):
        reach = inner_along * math.sqrt(max(0.0, 1 - (offset / inner_across) ** 2))
        middle = center + across * offset
        mr.cylinder(part, 'bronze', middle - along * reach, middle + along * reach, 0.22, 4, caps=False)
    for offset in np.arange(-7.2, 7.3, 1.4):
        reach = inner_across * math.sqrt(max(0.0, 1 - (offset / inner_along) ** 2))
        middle = center + along * offset + face * 0.05
        mr.cylinder(part, 'bronze', middle - across * reach, middle + across * reach, 0.22, 4, caps=False)
    return part.arrays('bronze')


SCULPT = None
COARSE = 1.0            # грубая сетка: знак поля везде
BAND = 1.6              # у поверхности (|поле| меньше BAND по грубой сетке) поле считается точно

# ---------------------------------------------------------------- малая статуя и части гиганта (02.12.2026)
#
# Одна лепка - две статуи разного размера: малая (SMALL от прежней, целиком, с плитой; четыре
# на углах постамента) и гигант (GIANT от прежней, без плиты, по частям: ноги стоят на
# постаменте, таз висит на кране, торс, голова и руки лежат на площадках команд). Части - поле
# операций своих частей тела (Sculpt.part), обрезанное плоскостями по суставам: таз - у
# тазобедренных суставов (ось таза), талия - на середине поясницы, шея - на середине шеи, руки -
# у плечевых суставов (поперёк плеча; у торса остаётся начало плеча до среза). Плоскость -
# max(поле, расстояние до неё со знаком): срез плоский и закрытый.
SMALL = 0.75
GIANT = 2.0
SMALL_SCALE = SCALE * SMALL         # q3_scale моделей
GIANT_SCALE = SCALE * GIANT
HIP_PLANE = ((POINTS['hip_l'] + POINTS['hip_r']) / 2, AXES['pelvis'][:, 2])
WAIST_PLANE = (POINTS['lumbar'] + (POINTS['thoracic'] - POINTS['lumbar']) * 0.5, AXES['abdomen'][:, 2])
# шея: голова запрокинута к мячу - срез ближе к основанию шеи, поперёк линии C7 - затылок (поперёк оси
# шеи срезал лицо и подбородок)
NECK_PLANE = (POINTS['neck'] + (POINTS['head'] - POINTS['neck']) * 0.3, unit(POINTS['head'] - POINTS['neck']))
SHOULDER_PLANES = {side: (POINTS[f'shoulder_{side}'], unit(POINTS[f'elbow_{side}'] - POINTS[f'shoulder_{side}'])) for side in 'lr'}
MODELS = {
    # имя: (масштаб, треугольников, ракетка, лёжа - (ось фигуры вдоль x, ось фигуры вверх) или None,
    #       шаг мелкой сетки - делит COARSE нацело: голове гиганта мельче, иначе лицо рваное)
    'athlete': (SMALL_SCALE, 36000, True, None, 0.5),
    'giant_legs': (GIANT_SCALE, 36000, False, None, 0.5),
    'giant_pelvis': (GIANT_SCALE, 14000, False, None, 0.5),
    'giant_torso': (GIANT_SCALE, 24000, False, ('thorax', 2, 'thorax', 0), 0.5),     # на спине, голова по +x
    'giant_head': (GIANT_SCALE, 24000, False, ('head', 0, 'head', 1), 0.25),         # на правом ухе, лицо по +x
    'giant_arm_l': (GIANT_SCALE, 12000, False, ('arm_l', None, 'forearm_l', 0), 0.5),
    'giant_arm_r': (GIANT_SCALE, 16000, True, ('flat',), 0.5),   # плашмя: вверх - наименьший размер (рука с ракеткой не в одной плоскости)
}


def plane(points, place):
    point, normal = place
    return (points - point) @ normal          # больше нуля - по нормали от плоскости


def part_field(name):
    """поле модели name (MODELS): функция (точки, запас) -> значения"""
    def evaluate(parts):
        return lambda points, margin: SCULPT.evaluate(points.copy(), margin=margin, parts=parts)
    if name == 'athlete':
        return lambda points, margin: SCULPT.evaluate(points.copy(), margin=margin)
    if name == 'giant_legs':
        legs = evaluate({'legs', 'shoes', 'shorts_legs'})
        return lambda points, margin: np.maximum(legs(points, margin), plane(points, HIP_PLANE))
    if name == 'giant_pelvis':
        pelvis = evaluate({'trunk', 'shorts', 'legs', 'shorts_legs'})
        return lambda points, margin: np.maximum.reduce([pelvis(points, margin), -plane(points, HIP_PLANE),
                                                         plane(points, WAIST_PLANE)])
    if name == 'giant_torso':
        trunk = evaluate({'trunk', 'neck'})
        shoulders = {side: evaluate({f'shoulder_{side}'}) for side in 'lr'}

        def torso(points, margin):
            field = trunk(points, margin)
            for side in 'lr':
                field = smooth_union(field, np.maximum(shoulders[side](points, margin), plane(points, SHOULDER_PLANES[side])), 1.8)
            return np.maximum.reduce([field, -plane(points, WAIST_PLANE), plane(points, NECK_PLANE)])
        return torso
    if name == 'giant_head':
        head = evaluate({'head', 'neck'})
        return lambda points, margin: np.maximum(head(points, margin), -plane(points, NECK_PLANE))
    side = name[-1]
    arm = evaluate({f'shoulder_{side}', f'arm_{side}'})
    return lambda points, margin: np.maximum(arm(points, margin), -plane(points, SHOULDER_PLANES[side]))


def loader_surfaces(faces):
    """сколько поверхностей сделает из сетки загрузчик glb игры (tr_model_glb.c: подряд по
    треугольникам, в поверхности не больше 499 вершин и 499 треугольников, всего не больше 256)"""
    surfaces, verts, tris, seen = 0, 0, 0, set()
    for triangle in faces:
        new = sum(1 for corner in triangle if corner not in seen)
        if surfaces == 0 or verts + new > 499 or tris + 1 > 499:
            surfaces, verts, tris, seen = surfaces + 1, 0, 0, set()
            new = len(set(triangle))
        seen.update(int(corner) for corner in triangle)
        verts, tris = verts + new, tris + 1
    return surfaces


def surface(name='athlete', triangles=None):
    """поверхность модели: поле на грубой сетке (COARSE), у поверхности - точно на мелкой (VOXEL),
    marching cubes, упрощение, порядок треугольников - по месту (поверхности загрузчика игры
    заполняются плотнее), нормали - по разностям поля; ракетка - отдельной сеткой"""
    global SCULPT
    from skimage.measure import marching_cubes
    from scipy.ndimage import map_coordinates, zoom
    import meshoptimizer
    if SCULPT is None:
        SCULPT = sculpt()
    scale, budget, with_racket, _, voxel = MODELS[name]
    triangles = triangles or budget
    field = part_field(name)
    stack = np.array(list(POINTS.values()))
    low = np.floor(np.minimum(stack.min(axis=0) - 8.0, np.array([BASE[0], BASE[1], BASE[2]]) - 2.0))
    high = np.ceil(np.maximum(stack.max(axis=0) + 8.0, np.array([BASE[3], BASE[4], 1.0]) + 2.0))
    axes = [np.arange(low[index], high[index] + COARSE / 2, COARSE) for index in range(3)]
    grid = np.stack(np.meshgrid(*axes, indexing='ij'), axis=-1).reshape(-1, 3)
    coarse = field(grid, BAND + 2 * COARSE + 2.0).reshape([len(axis) for axis in axes]).astype(np.float32)
    ratio = int(round(COARSE / voxel))
    assert abs(ratio * voxel - COARSE) < 1e-9, 'шаг мелкой сетки должен делить COARSE нацело'
    shape = [(size - 1) * ratio + 1 for size in coarse.shape]
    volume = zoom(coarse, [target / size for target, size in zip(shape, coarse.shape)], order=1, grid_mode=False)
    assert list(volume.shape) == shape, (volume.shape, shape)
    band = np.nonzero(np.abs(volume) < BAND)
    for start in range(0, len(band[0]), 1500000):
        index = tuple(component[start:start + 1500000] for component in band)
        points = low + np.stack(index, axis=1) * voxel
        volume[index] = field(points, BAND + 2.5)
    verts, faces, _, _ = marching_cubes(volume, 0.0, spacing=(voxel, voxel, voxel))
    verts = verts + low
    full = len(faces)
    # обход marching_cubes уже наружу для поля «минус внутри»
    indices = faces.astype(np.uint32).ravel()
    destination = np.zeros_like(indices)
    count = meshoptimizer.simplify(destination, indices, verts.astype(np.float32), target_index_count=triangles * 3,
                                   target_error=0.01)
    simplified = destination[:count].copy()
    ordered = np.zeros_like(simplified)
    meshoptimizer.optimize_vertex_cache(ordered, simplified, index_count=len(simplified), vertex_count=len(verts))
    faces = ordered.reshape(-1, 3)
    used, first = np.unique(faces.ravel(), return_index=True)
    order = used[np.argsort(first)]                     # вершины - в порядке первого появления
    remap = np.full(len(verts), -1)
    remap[order] = np.arange(len(order))
    verts = verts[order]
    faces = remap[faces]
    coords = ((verts - low) / voxel).T
    normals = np.zeros_like(verts)
    for axis in range(3):
        step = np.zeros((3, 1))
        step[axis] = 1.0
        normals[:, axis] = map_coordinates(volume, coords + step, order=1) - map_coordinates(volume, coords - step, order=1)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True) + 1e-9
    triangle = verts[faces]
    winding = np.cross(triangle[:, 1] - triangle[:, 0], triangle[:, 2] - triangle[:, 0])
    agree = (np.einsum('ij,ij->i', winding, normals[faces[:, 0]]) > 0).mean()
    assert agree > 0.95, f'{name}: обход треугольников против нормалей: {agree:.2f}'
    if with_racket:
        racket_positions, racket_normals, _, racket_faces = racket_mesh()
        faces = np.concatenate([faces, racket_faces + len(verts)])
        verts = np.concatenate([verts, racket_positions])
        normals = np.concatenate([normals, racket_normals])
    print(f'{name}: grid {shape}, band {len(band[0])} points, marching cubes {full} -> {len(faces)} triangles, '
          f'game surfaces {loader_surfaces(faces)} of 256')
    return verts, normals, faces


def figure_axis(spec_segment, spec_index, verts):
    """ось фигуры: столбец оси сегмента или (index None) главная ось вершин части"""
    if spec_index is not None:
        return AXES[spec_segment][:, spec_index]
    centred = verts - verts.mean(axis=0)
    values, vectors = np.linalg.eigh(centred.T @ centred)
    return vectors[:, 2]


def lying(name, verts, normals):
    """части на площадках: поворот (ось вдоль - в x, ось вверх - в z; для руки с ракеткой ось
    вверх - нормаль к плоскости руки), затем на z = 0 и серединой в начало координат"""
    spec = MODELS[name][3]
    if spec is None:
        return verts, normals
    if spec[0] == 'flat':                        # плашмя: вверх - наименьший размер, вдоль - наибольший
        centred = verts - verts.mean(axis=0)
        _, vectors = np.linalg.eigh(centred.T @ centred)
        along, up = vectors[:, 2], vectors[:, 0]
    else:
        along = unit(figure_axis(spec[0], spec[1], verts))
    if spec[0] == 'flat':
        pass
    elif spec[2] == 'forearm_l':
        up = AXES['forearm_l'][:, 0]
    else:
        up = AXES[spec[2]][:, spec[3]]
    up = unit(up - along * (up @ along))
    rotation = np.array([along, np.cross(up, along), up])       # строки: новые x, y, z
    verts, normals = verts @ rotation.T, normals @ rotation.T
    low, high = verts.min(axis=0), verts.max(axis=0)
    verts = verts - np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]])
    return verts, normals


def collision_slices(verts, step=12.0, cell=3.0):
    """столкновения модели (единицы карты, оси модели): по горизонтальным слоям высотой step -
    прямоугольники вокруг связных пятен вершин слоя (сетка cell, пятна через одну клетку
    сливаются); слои двух соседних высот с одинаковым пятном не объединяются - кирпичики"""
    return [box for box, _ in slice_spots(verts, step, cell)]


def shadow_casters(verts, step=12.0, cell=3.0, grid=1.5):
    """тень модели (02.12.2026; единицы карты, оси модели): выпуклые оболочки вершин тех же
    пятен слоя, что у столкновений, - вершины оболочки (сначала сведённые к сетке grid).
    Раньше тень была кирпичиками столкновений, ужатыми к середине: на земле - пила по краю"""
    from scipy.spatial import ConvexHull
    casters = []
    for _, points in slice_spots(verts, step, cell):
        snapped = np.unique(np.round(points / grid) * grid, axis=0)
        if len(snapped) < 4:
            continue
        try:
            hull = ConvexHull(snapped)
        except Exception:
            continue                # плоское пятно
        casters.append([[round(float(value), 1) for value in snapped[index]] for index in hull.vertices])
    return casters


def slice_spots(verts, step, cell):
    """пятна слоёв: (прямоугольник [x0, y0, x1, y1, z0, z1], вершины пятна в 3d)"""
    from scipy import ndimage
    boxes = []
    low_z, high_z = verts[:, 2].min(), verts[:, 2].max()
    z0 = low_z
    while z0 < high_z - 0.5:
        z1 = min(z0 + step, high_z)
        layer3d = verts[(verts[:, 2] >= z0 - 1) & (verts[:, 2] <= z1 + 1)]
        layer = layer3d[:, :2]
        if len(layer) >= 4:
            origin = layer.min(axis=0) - cell
            cells = np.floor((layer - origin) / cell).astype(int)
            grid = np.zeros(cells.max(axis=0) + 3, bool)
            grid[cells[:, 0], cells[:, 1]] = True
            labels, count = ndimage.label(ndimage.binary_dilation(grid, iterations=1))
            owner = labels[cells[:, 0], cells[:, 1]]
            for label in range(1, count + 1):
                points = layer[owner == label]
                if len(points) < 6:
                    continue
                x0, y0 = points.min(axis=0)
                x1, y1 = points.max(axis=0)
                boxes.append(([round(float(x0), 1), round(float(y0), 1), round(float(x1), 1), round(float(y1), 1),
                               round(float(z0), 1), round(float(z1), 1)], layer3d[owner == label]))
        z0 = z1
    return boxes


def preview(path, verts, faces):
    """три вида (спереди, слева, три четверти сверху) простым растеризатором с буфером глубины"""
    from PIL import Image
    size = 520
    views = []
    for yaw, pitch in ((0.0, 0.0), (math.pi / 2, 0.0), (-0.75, 0.35)):
        rotate = np.array([[math.cos(yaw), math.sin(yaw), 0], [-math.sin(yaw), math.cos(yaw), 0], [0, 0, 1]])
        tilt = np.array([[math.cos(pitch), 0, math.sin(pitch)], [0, 1, 0], [-math.sin(pitch), 0, math.cos(pitch)]])
        view = verts @ rotate.T @ tilt.T            # смотрим из +x: экран - y (влево) и z, глубина - x
        low, high = view.min(axis=0), view.max(axis=0)
        scale = (size - 20) / max(high[1] - low[1], high[2] - low[2])
        screen_x = (view[:, 1] - low[1]) * scale + 10
        screen_y = (high[2] - view[:, 2]) * scale + 10
        depth = view[:, 0]
        image = np.full((size, size), 235.0)
        zbuffer = np.full((size, size), -1e9)
        light = unit((0.6, 0.4, 0.7))
        triangles = view[faces]
        normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-9
        shade = np.abs(normal @ light) * 180 + 40
        for face, tone in zip(faces, shade):
            xs, ys, ds = screen_x[face], screen_y[face], depth[face]
            x0, x1 = int(max(xs.min(), 0)), int(min(xs.max() + 1, size))
            y0, y1 = int(max(ys.min(), 0)), int(min(ys.max() + 1, size))
            if x1 <= x0 or y1 <= y0:
                continue
            grid_x, grid_y = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
            denominator = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
            if abs(denominator) < 1e-9:
                continue
            weight_a = ((ys[1] - ys[2]) * (grid_x - xs[2]) + (xs[2] - xs[1]) * (grid_y - ys[2])) / denominator
            weight_b = ((ys[2] - ys[0]) * (grid_x - xs[2]) + (xs[0] - xs[2]) * (grid_y - ys[2])) / denominator
            weight_c = 1 - weight_a - weight_b
            inside = (weight_a >= 0) & (weight_b >= 0) & (weight_c >= 0)
            pixel_depth = weight_a * ds[0] + weight_b * ds[1] + weight_c * ds[2]
            region = zbuffer[y0:y1, x0:x1]
            update = inside & (pixel_depth > region)
            region[update] = pixel_depth[update]
            image[y0:y1, x0:x1][update] = tone
        views.append(image)
    Image.fromarray(np.concatenate(views, axis=1).astype(np.uint8)).save(path)


def closeup(verts, normals, faces, centre, radius, yaw, pitch, size=420, basis=None):
    """крупный план: кадр radius вокруг centre, вид с направления yaw/pitch (или basis - строки:
    к зрителю, вправо на экране, вверх), гладкое освещение по нормалям вершин"""
    if basis is None:
        rotate = np.array([[math.cos(yaw), math.sin(yaw), 0], [-math.sin(yaw), math.cos(yaw), 0], [0, 0, 1]])
        tilt = np.array([[math.cos(pitch), 0, math.sin(pitch)], [0, 1, 0], [-math.sin(pitch), 0, math.cos(pitch)]])
        turn = tilt @ rotate
    else:
        turn = np.asarray(basis, dtype=float)
    view = (verts - centre) @ turn.T
    shading_normals = normals @ turn.T
    light = unit((0.75, 0.45, 0.5))
    tone = np.clip(shading_normals @ light, 0, 1) * 170 + np.clip(shading_normals[:, 0], 0, 1) * 30 + 35
    scale = size / (2 * radius)
    screen_x = (view[:, 1] + radius) * scale
    screen_y = (radius - view[:, 2]) * scale
    keep = np.all((np.abs(view[faces][:, :, 1]) < radius * 1.1) & (np.abs(view[faces][:, :, 2]) < radius * 1.1), axis=1)
    image = np.full((size, size), 235.0)
    zbuffer = np.full((size, size), -1e9)
    for face in faces[keep]:
        xs, ys, ds = screen_x[face], screen_y[face], view[face, 0]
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
        depth = weight_a * ds[0] + weight_b * ds[1] + weight_c * ds[2]
        region = zbuffer[y0:y1, x0:x1]
        update = inside & (depth > region)
        region[update] = depth[update]
        shade = weight_a * tone[face[0]] + weight_b * tone[face[1]] + weight_c * tone[face[2]]
        image[y0:y1, x0:x1][update] = shade[update]
    return image


def closeups(path, verts, normals, faces):
    """лицо спереди и в три четверти, торс спереди и сбоку, кисти"""
    from PIL import Image
    face_yaw = math.atan2(FACE[1], FACE[0])
    chest = AXES['thorax'][:, 0]
    chest_yaw = math.atan2(chest[1], chest[0])
    hand_l, hand_r = POINTS['wrist_l'] + AXES['hand_l'] @ np.array([0, 0, -5.0]), RACKET['fist']
    head_forward, head_left, head_up = AXES['head'][:, 0], AXES['head'][:, 1], AXES['head'][:, 2]

    def head_view(turn_angle):
        towards = head_forward * math.cos(turn_angle) + head_left * math.sin(turn_angle)
        right = np.cross(head_up, towards)          # вправо на экране при взгляде вдоль -towards: +y экрана
        return np.array([towards, -right, head_up])
    head_centre = at('head', (2.6, 0, 1.2))
    shots = [(head_centre, 5.6, 0, 0, head_view(0.0)), (head_centre, 5.6, 0, 0, head_view(0.7)),
             (head_centre, 6.4, 0, 0, head_view(1.57)),
             (at('thorax', (0, 0, 2.0)), 17.0, chest_yaw, 0.0, None), (at('thorax', (0, 0, 2.0)), 17.0, chest_yaw + 1.9, 0.0, None),
             (at('thorax', (0, 0, 2.0)), 17.0, chest_yaw + math.pi, 0.0, None),
             (hand_l, 5.0, chest_yaw + 0.4, 0.0, None), (hand_r, 5.0, chest_yaw - 1.0, 0.0, None),
             (at('thigh_l', (0, 0, -12.0)), 20.0, chest_yaw - 0.4, 0.0, None), (POINTS['ankle_r'], 9.0, chest_yaw - 0.6, 0.3, None)]
    tiles = [closeup(verts, normals, faces, centre, radius, yaw, pitch, basis=basis) for centre, radius, yaw, pitch, basis in shots]
    rows = [np.concatenate(tiles[index:index + 5], axis=1) for index in range(0, len(tiles), 5)]
    Image.fromarray(np.concatenate(rows, axis=0).astype(np.uint8)).save(path)


def write(out, name, verts, normals, faces, scale):
    import make_robots as mr
    part = mr.Part()
    part.add('bronze', verts, normals, verts[:, [0, 2]] / 32.0, faces)
    root = mr.Node(name, (0, 0, 0), part)
    folder = os.path.join(out, FOLDER)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f'{name}.glb')
    mr.write_glb(path, root, [], 1.0, FOLDER)
    data = open(path, 'rb').read()
    length = struct.unpack('<I', data[12:16])[0]
    document = json.loads(data[20:20 + length])
    binary = data[20 + length + 8:]
    document['asset'].setdefault('extras', {}).update({'walker_no_muzzle': True, 'walker_ground_dirt': 0, 'q3_scale': scale})
    text = json.dumps(document, separators=(',', ':')).encode()
    text += b' ' * ((4 - len(text) % 4) % 4)
    with open(path, 'wb') as handle:
        handle.write(struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(text) + 8 + len(binary)))
        handle.write(struct.pack('<II', len(text), 0x4E4F534A)); handle.write(text)
        handle.write(struct.pack('<II', len(binary), 0x004E4942)); handle.write(binary)
    shader = os.path.join(out, 'scripts', 'walker_site_statue.shader')
    os.makedirs(os.path.dirname(shader), exist_ok=True)
    if not os.path.exists(shader):
        open(shader, 'w').write('// WALKER: statues of wk_site (make_site_statue.py, bake_weapons.py)\n')
    print(f'{name}: {len(faces)} triangles, height {verts[:, 2].max() - verts[:, 2].min():.1f} x {scale} = '
          f'{(verts[:, 2].max() - verts[:, 2].min()) * scale:.0f} units')


def layout_entry(name, verts, scale):
    """раскладка модели для карты (единицы карты, оси модели): столкновения, низ и верх"""
    mapped = verts * scale
    entry = {'scale': scale, 'collision': collision_slices(mapped), 'casters': shadow_casters(mapped), 'low': round(float(mapped[:, 2].min()), 1),
             'high': round(float(mapped[:, 2].max()), 1)}
    if name == 'giant_legs':
        entry['ankle_middle'] = [round(float(value), 1) for value in (POINTS['ankle_l'] + POINTS['ankle_r']) / 2 * scale]
        entry['stance'] = [round(float(value), 4) for value in unit((POINTS['ankle_l'] - POINTS['ankle_r'])[:2])]
        entry['hip_cut'] = round(float(HIP_PLANE[0][2] * scale), 1)
    if name == 'giant_pelvis':
        # стропы: четыре точки на срезе у талии (оси талии: вперёд, влево), середина среза
        point, normal = WAIST_PLANE
        forward = unit(AXES['abdomen'][:, 0] - normal * (AXES['abdomen'][:, 0] @ normal))
        left = np.cross(normal, forward)
        top = mapped[np.abs(plane(verts, WAIST_PLANE)) < 0.6]
        centre = top.mean(axis=0) if len(top) else point * scale
        entry['top_centre'] = [round(float(value), 1) for value in centre]
        entry['slings'] = [[round(float(value), 1) for value in centre + (forward * dx + left * dy) * scale]
                           for dx, dy in ((3.0, 4.5), (3.0, -4.5), (-3.0, 4.5), (-3.0, -4.5))]
    return entry


def build(out, names=None):
    """модели в out/models/sitestatue и раскладка statue_layout.json"""
    layout = {}
    for name in names or MODELS:
        scale = MODELS[name][0]
        verts, normals, faces = surface(name)
        verts, normals = lying(name, verts, normals)
        write(out, name, verts, normals, faces, scale)
        layout[name] = layout_entry(name, verts, scale)
    with open(os.path.join(out, FOLDER, 'statue_layout.json'), 'w') as handle:
        json.dump(layout, handle, indent=1)
    return layout


def main(argv):
    if len(argv) >= 3 and argv[1] == '--preview':
        names = argv[3:] or list(MODELS)
        tiles = []
        from PIL import Image
        for name in names:
            verts, normals, faces = surface(name)
            verts, normals = lying(name, verts, normals)
            path = argv[2].replace('.png', f'_{name}.png')
            preview(path, verts, faces)
            tiles.append(Image.open(path))
            print(f'{name}: {len(faces)} triangles, bounds {verts.min(axis=0).round(1)} {verts.max(axis=0).round(1)}')
        sheet = Image.new('RGB', (max(tile.width for tile in tiles), sum(tile.height for tile in tiles)), 'white')
        offset = 0
        for tile in tiles:
            sheet.paste(tile, (0, offset))
            offset += tile.height
        sheet.save(argv[2])
        return 0
    if len(argv) == 2:
        build(argv[1])
        return 0
    print(__doc__)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
