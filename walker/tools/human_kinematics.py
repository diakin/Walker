#!/usr/bin/env python3
"""
Кинематическая модель тела человека (02.12.2026; план - walker/docs/human_kinematics_plan.md).

    human_kinematics.py --figure <out.png>   нулевая поза (виды с линиями высот по источнику)
                                             и поза проверки знаков углов
    human_kinematics.py --table              пропорции модели против источников, пределы
    human_kinematics.py --ik-figure <out.png>  проверочные задачи обратной кинематики
    human_kinematics.py --trophy <out.png> <фото...>  положение трофея рядом с образцами,
                                             проверка правил подачи
    human_kinematics.py --viewer <out.html>  страница: кости (data/human_skeleton.json), ползунки углов, готовые позы, перетаскивание
                                             кисти или стопы (обратная кинематика в браузере)

Скелет - дерево жёстких сегментов от таза; в суставах - степени свободы с анатомическими
именами и пределами. Поза - словарь углов в градусах: {'shoulder_l.flexion': 90, ...}; углы,
которых нет в словаре, равны нулю. Прямая кинематика (forward) даёт положение и поворот
каждого сегмента и мировые координаты всех точек скелета.

Оси (как у статуи и карты): x - вперёд, y - влево, z - вверх; правая тройка. Соответствие
осям ISB (X вперёд, Y вверх, Z вправо): x = X, y = -Z, z = Y.

Нулевая поза: стоит прямо, руки опущены вдоль тела ладонями к бёдрам (предплечье в среднем
положении между пронацией и супинацией: от него отсчитаны пределы в справочниках), стопы
параллельно, взгляд вперёд. В нулевой позе оси всех сегментов совпадают с мировыми.

Углы сустава - последовательные повороты вокруг осей сегмента (как в системах координат
суставов ISB: сначала сгибание вокруг поперечной оси, затем отведение вокруг оси вперёд,
затем вращение вокруг длинной оси). Для плеча ISB рекомендует последовательность «плоскость
подъёма - подъём - вращение»; здесь та же, что у бедра (сгибание - отведение - вращение):
так позы записываются клиническими словами. Знаки: положительное сгибание - сегмент вперёд;
отведение - от средней линии; вращение конечности - внутрь; у позвоночника и шеи наклон -
вправо, поворот - влево.

Плечевой пояс (грудино-ключичный сустав): если углы ключицы в позе не заданы, подъём ключицы
считается по подъёму плеча - плечелопаточный ритм (первые 30° подъёма почти без движения
лопатки, дальше вместе; RHYTHM - допущение модели, см. документ).

Длины - в долях роста (height = 1); для статуи height = 90, в сантиметрах - 180.
"""
import math
import sys

import numpy as np

# ---------------------------------------------------------------- данные

# Drillis & Contini (1966), по Winter (2005), рис. «длины сегментов в долях роста H»
DRILLIS = {
    'vertex': 1.000, 'chin': 0.870, 'shoulder': 0.818, 'elbow': 0.630, 'wrist': 0.485, 'fingertip': 0.377,
    'hip': 0.530, 'knee': 0.285, 'ankle': 0.039,
    'head': 0.130, 'upper_arm': 0.186, 'forearm': 0.146, 'hand': 0.108,
    'shoulder_width': 0.259, 'hip_width': 0.191, 'foot_length': 0.152, 'foot_breadth': 0.055,
}
# de Leva (1996), мужчины, рост 1741 мм: длины по центрам суставов, мм (для сверки ног и стопы)
DE_LEVA_STATURE = 1741.0
DE_LEVA = {'thigh': 422.2, 'shank': 434.0, 'foot': 258.1}

# de Leva (1996), мужчины: доля массы тела и центр масс сегмента от проксимального конца
# (доля длины). Бедро, голень, стопа сверены с табл. 5 (PMC9602786); остальные - по той же
# таблице de Leva (голова с шеей, туловище тремя частями, плечо, предплечье, кисть)
MASS = {'head': 0.0694, 'thorax': 0.1596, 'abdomen': 0.1633, 'pelvis': 0.1117,
        'upper_arm': 0.0271, 'forearm': 0.0162, 'hand': 0.0061, 'thigh': 0.1416, 'shank': 0.0433, 'foot': 0.0137}
CENTRE = {'thigh': ('hip', 'knee', 0.4095), 'shank': ('knee', 'ankle', 0.4459), 'foot': ('heel', 'toe_tip', 0.4415),
          'upper_arm': ('shoulder', 'elbow', 0.5), 'forearm': ('elbow', 'wrist', 0.5), 'hand': ('wrist', 'fingertip', 0.5)}

# допущения модели (доли роста): положения, которых нет в таблице Drillis & Contini.
# 02.12.2026: центры тазобедренных и плечевых суставов по ширине и высота L5/S1 - по скелету
# OpenSim Rajagopal 2016 (human_skeleton.py --measure): у Drillis ширина плеч - между
# акромионами, центр сустава глубже на 5 см
ASSUMED = {
    'hip_joint_half': 0.046,        # половина расстояния между центрами тазобедренных суставов
    'shoulder_joint_half': 0.102,   # центр плечевого сустава от средней линии
    'lumbar_joint': (-0.020, 0.606),     # L5/S1: (вперёд, высота)
    'thoracic_joint': (-0.025, 0.680),   # T12/L1
    'neck_joint': (-0.030, 0.860),       # C7/T1
    'head_joint': (-0.012, 0.915),       # затылочно-атлантный
    'sternoclavicular': (-0.013, 0.010, 0.822),  # (вперёд, вбок, высота): от C7/T1 как у OpenSim, чуть выше центра плеча
    'shoulder_back': -0.021,        # центр плечевого сустава: на 0,009 впереди C7/T1, как у OpenSim
    'heel_back': 0.035,             # пятка позади лодыжки
    'toe_joint': 0.080,             # плюснефаланговый сустав впереди лодыжки
    'eye_forward': 0.050,
}
RHYTHM_START = 30.0     # первые 30° подъёма плеча лопатка почти неподвижна
RHYTHM = 0.25           # подъём ключицы на градус подъёма плеча сверх 30° (допущение)

# степень свободы: (имя, ось сегмента, знак для левой стороны, знак для правой, нижний,
# верхний предел, подпись). Ось - 'x' (вперёд), 'y' (влево), 'z' (вверх). Знак переводит
# анатомический угол в поворот вокруг оси по правилу правой руки.
FLEX = ('flexion', 'y', -1, -1)        # сегмент вниз от сустава (конечности): низ уходит вперёд
BEND = ('flexion', 'y', 1, 1)          # сегмент вверх от сустава (позвоночник, шея): верх уходит вперёд
# сустав: (имя, сегмент-родитель, сегмент-ребёнок, [(степень свободы, пределы, подпись)])
JOINTS = [
    ('lumbar', 'pelvis', 'abdomen', [(BEND, -15, 30, 'сгибание (наклон вперёд)'),
                                     (('lateral', 'x', 1, 1), -15, 15, 'наклон вправо'),
                                     (('rotation', 'z', 1, 1), -10, 10, 'поворот влево')]),
    ('thoracic', 'abdomen', 'thorax', [(BEND, -10, 20, 'сгибание (наклон вперёд)'),
                                       (('lateral', 'x', 1, 1), -10, 10, 'наклон вправо'),
                                       (('rotation', 'z', 1, 1), -20, 20, 'поворот влево')]),
    ('neck', 'thorax', 'neck', [(BEND, -40, 30, 'сгибание (кивок вперёд)'),
                                (('lateral', 'x', 1, 1), -25, 25, 'наклон вправо'),
                                (('rotation', 'z', 1, 1), -45, 45, 'поворот влево')]),
    ('head', 'neck', 'head', [(BEND, -35, 30, 'сгибание (кивок вперёд)'),
                              (('lateral', 'x', 1, 1), -20, 20, 'наклон вправо'),
                              (('rotation', 'z', 1, 1), -35, 35, 'поворот влево')]),
]
for side in ('l', 'r'):
    JOINTS += [
        (f'clavicle_{side}', 'thorax', f'clavicle_{side}', [(('elevation', 'x', 1, -1), -10, 45, 'подъём'),
                                                           (('protraction', 'z', -1, 1), -15, 20, 'вынос вперёд')]),
        (f'shoulder_{side}', f'clavicle_{side}', f'upper_arm_{side}', [(FLEX, -50, 180, 'сгибание (рука вперёд-вверх)'),
                                                                      (('abduction', 'x', 1, -1), -50, 180, 'отведение'),
                                                                      (('rotation', 'z', -1, 1), -90, 90, 'вращение внутрь')]),
        (f'elbow_{side}', f'upper_arm_{side}', f'forearm_{side}', [(FLEX, 0, 140, 'сгибание')]),
        (f'forearm_{side}', f'forearm_{side}', f'forearm_{side}', [(('pronation', 'z', -1, 1), -80, 80, 'пронация (ладонь назад)')]),
        (f'wrist_{side}', f'forearm_{side}', f'hand_{side}', [(('flexion', 'x', -1, 1), -60, 60, 'сгибание (к ладони)'),
                                                             (('deviation', 'y', -1, -1), -30, 20, 'отведение к большому пальцу')]),
        # сгибание бедра 120: AAOS 128 ± 7 (колено согнуто); при прямом колене реально 90-100,
        # связь с коленом не моделируется
        (f'hip_{side}', 'pelvis', f'thigh_{side}', [(FLEX, -30, 120, 'сгибание (бедро вперёд)'),
                                                   (('abduction', 'x', 1, -1), -20, 40, 'отведение'),
                                                   (('rotation', 'z', -1, 1), -50, 40, 'вращение внутрь')]),
        (f'knee_{side}', f'thigh_{side}', f'shank_{side}', [(('flexion', 'y', 1, 1), 0, 150, 'сгибание')]),
        # тыльное сгибание 35: под весом тела (фигуры стоят); без нагрузки по справочнику 20,
        # под нагрузкой у молодых здоровых меньше 30 считается ограничением
        (f'ankle_{side}', f'shank_{side}', f'foot_{side}', [(('dorsiflexion', 'y', -1, -1), -50, 35, 'тыльное сгибание (носок вверх)'),
                                                           (('inversion', 'x', -1, 1), -15, 35, 'супинация (подошва внутрь)')]),
        (f'toes_{side}', f'foot_{side}', f'toes_{side}', [(('extension', 'y', -1, -1), -30, 60, 'разгибание (пальцы вверх)')]),
    ]
ROOT = [('pelvis.tilt', 'y', 1, 'наклон таза вперёд'), ('pelvis.list', 'x', 1, 'наклон таза вправо'),
        ('pelvis.rotation', 'z', 1, 'поворот таза влево')]


def dof_table():
    """[(ключ позы, сустав, имя степени, ось, знак, нижний, верхний, подпись, сторона)]"""
    rows = []
    for joint, _, _, dofs in JOINTS:
        side = joint[-1] if joint[-2:] in ('_l', '_r') else ''
        for (name, axis, sign_left, sign_right), low, high, label in dofs:
            rows.append((f'{joint}.{name}', joint, name, axis, sign_right if side == 'r' else sign_left, low, high, label, side))
    return rows


DOFS = dof_table()
LIMITS = {key: (low, high) for key, _, _, _, _, low, high, _, _ in DOFS}


# ---------------------------------------------------------------- скелет в нулевой позе

def zero_points(height=1.0):
    """{точка: (сегмент, положение в нулевой позе)}; точки суставов принадлежат дочернему
    сегменту (их положение - начало его системы координат)"""
    d = {key: value * height for key, value in DRILLIS.items()}
    a = {key: (np.array(value) * height if isinstance(value, tuple) else value * height) for key, value in ASSUMED.items()}
    points = {
        'pelvis': ('pelvis', (0, 0, d['hip'])),
        'lumbar': ('abdomen', (a['lumbar_joint'][0], 0, a['lumbar_joint'][1])),
        'thoracic': ('thorax', (a['thoracic_joint'][0], 0, a['thoracic_joint'][1])),
        'neck': ('neck', (a['neck_joint'][0], 0, a['neck_joint'][1])),
        'head': ('head', (a['head_joint'][0], 0, a['head_joint'][1])),
        'vertex': ('head', (-0.005 * height, 0, d['vertex'])),
        'chin': ('head', (0.055 * height, 0, d['chin'])),
        'eyes': ('head', (a['eye_forward'], 0, (d['vertex'] + d['chin']) / 2 + 0.005 * height)),
    }
    for side, sign in (('l', 1), ('r', -1)):
        shoulder_y = sign * a['shoulder_joint_half']
        hip_y = sign * a['hip_joint_half']
        sternoclavicular = a['sternoclavicular']
        points.update({
            f'clavicle_{side}': (f'clavicle_{side}', (sternoclavicular[0], sign * sternoclavicular[1], sternoclavicular[2])),
            f'shoulder_{side}': (f'upper_arm_{side}', (a['shoulder_back'], shoulder_y, d['shoulder'])),
            f'elbow_{side}': (f'forearm_{side}', (a['shoulder_back'], shoulder_y, d['shoulder'] - d['upper_arm'])),
            f'wrist_{side}': (f'hand_{side}', (a['shoulder_back'], shoulder_y, d['shoulder'] - d['upper_arm'] - d['forearm'])),
            f'fingertip_{side}': (f'hand_{side}', (a['shoulder_back'], shoulder_y,
                                                   d['shoulder'] - d['upper_arm'] - d['forearm'] - d['hand'])),
            f'thumb_{side}': (f'hand_{side}', (a['shoulder_back'] + 0.025 * height, shoulder_y - sign * 0.005 * height,
                                               d['shoulder'] - d['upper_arm'] - d['forearm'] - 0.045 * height)),
            f'hip_{side}': (f'thigh_{side}', (0, hip_y, d['hip'])),
            f'knee_{side}': (f'shank_{side}', (0, hip_y, d['knee'])),
            f'ankle_{side}': (f'foot_{side}', (0, hip_y, d['ankle'])),
            f'heel_{side}': (f'foot_{side}', (-a['heel_back'], hip_y, 0)),
            f'toes_{side}': (f'toes_{side}', (a['toe_joint'], hip_y, 0.010 * height)),
            f'toe_tip_{side}': (f'toes_{side}', (d['foot_length'] - a['heel_back'], hip_y, 0.004 * height)),
        })
    return {name: (segment, np.array(position, dtype=float)) for name, (segment, position) in points.items()}


_ZERO_CACHE = {}


def zero_points_cached(height):
    if height not in _ZERO_CACHE:
        _ZERO_CACHE[height] = zero_points(height)
    return _ZERO_CACHE[height]


# сегмент: (родитель, точка сустава - начало сегмента)
SEGMENTS = {'pelvis': (None, 'pelvis'), 'abdomen': ('pelvis', 'lumbar'), 'thorax': ('abdomen', 'thoracic'),
            'neck': ('thorax', 'neck'), 'head': ('neck', 'head')}
for _side in ('l', 'r'):
    SEGMENTS.update({f'clavicle_{_side}': ('thorax', f'clavicle_{_side}'), f'upper_arm_{_side}': (f'clavicle_{_side}', f'shoulder_{_side}'),
                     f'forearm_{_side}': (f'upper_arm_{_side}', f'elbow_{_side}'), f'hand_{_side}': (f'forearm_{_side}', f'wrist_{_side}'),
                     f'thigh_{_side}': ('pelvis', f'hip_{_side}'), f'shank_{_side}': (f'thigh_{_side}', f'knee_{_side}'),
                     f'foot_{_side}': (f'shank_{_side}', f'ankle_{_side}'), f'toes_{_side}': (f'foot_{_side}', f'toes_{_side}')})


# ---------------------------------------------------------------- прямая кинематика

def axis_rotation(axis, degrees):
    angle = math.radians(degrees)
    cos_value, sin_value = math.cos(angle), math.sin(angle)
    if axis == 'x':
        return np.array([[1, 0, 0], [0, cos_value, -sin_value], [0, sin_value, cos_value]])
    if axis == 'y':
        return np.array([[cos_value, 0, sin_value], [0, 1, 0], [-sin_value, 0, cos_value]])
    return np.array([[cos_value, -sin_value, 0], [sin_value, cos_value, 0], [0, 0, 1]])


DOFS_OF = {}
for _row in DOFS:
    DOFS_OF.setdefault(_row[1], []).append(_row)
JOINTS_OF = {}                  # дочерний сегмент -> суставы (у предплечья два: локоть и вращение)
for _joint, _, _child, _ in JOINTS:
    JOINTS_OF.setdefault(_child, []).append(_joint)
ROOT_SHIFT = ('pelvis.x', 'pelvis.y', 'pelvis.z')   # сдвиг таза из нулевого положения, единицы роста


def joint_rotation(joint, pose):
    """поворот дочернего сегмента относительно родителя: повороты степеней свободы по порядку"""
    rotation = np.eye(3)
    for key, _, _, axis, sign, _, _, _, _ in DOFS_OF[joint]:
        rotation = rotation @ axis_rotation(axis, sign * pose.get(key, 0.0))
    return rotation


def with_rhythm(pose):
    """подъём ключицы по подъёму плеча, если углы ключицы не заданы"""
    pose = dict(pose)
    for side in ('l', 'r'):
        if f'clavicle_{side}.elevation' in pose:
            continue
        arm = joint_rotation(f'shoulder_{side}', pose) @ np.array([0, 0, -1.0])
        elevation = math.degrees(math.acos(np.clip(-arm[2], -1, 1)))
        pose[f'clavicle_{side}.elevation'] = min(LIMITS[f'clavicle_{side}.elevation'][1],
                                                 RHYTHM * max(0.0, elevation - RHYTHM_START))
    return pose


def forward(pose=None, height=1.0, root=(0.0, 0.0, 0.0), rhythm=True):
    """{сегмент: (поворот 3×3, начало сегмента в мире)} и {точка: мировые координаты}"""
    pose = with_rhythm(pose or {}) if rhythm else dict(pose or {})
    points = zero_points_cached(height)
    root_rotation = np.eye(3)
    for key, axis, sign, _ in ROOT:
        root_rotation = root_rotation @ axis_rotation(axis, sign * pose.get(key, 0.0))
    root = np.asarray(root, float) + np.array([pose.get(key, 0.0) for key in ROOT_SHIFT])
    frames = {}
    joints_of = JOINTS_OF
    for segment, (parent, origin_point) in SEGMENTS.items():
        origin_zero = points[origin_point][1]
        if parent is None:
            frames[segment] = (root_rotation, origin_zero + np.asarray(root, float))
            continue
        parent_rotation, parent_origin = frames[parent]
        parent_zero = points[SEGMENTS[parent][1]][1]
        # углы плеча - рука относительно грудной клетки (как в справочниках: подъём руки
        # вместе с лопаткой); ключица поднимает только центр плечевого сустава
        rotation = frames['thorax'][0] if segment.startswith('upper_arm_') else parent_rotation
        for joint in joints_of.get(segment, []):
            rotation = rotation @ joint_rotation(joint, pose)
        frames[segment] = (rotation, parent_origin + parent_rotation @ (origin_zero - parent_zero))
    world = {}
    for name, (segment, position) in points.items():
        rotation, origin = frames[segment]
        world[name] = origin + rotation @ (position - points[SEGMENTS[segment][1]][1])
    return frames, world, pose


def check(pose):
    """[(ключ, угол, нижний, верхний)] - углы вне пределов и неизвестные ключи"""
    problems = []
    for key, value in pose.items():
        if key.startswith('pelvis.'):
            continue
        if key not in LIMITS:
            problems.append((key, value, None, None))
        elif not LIMITS[key][0] <= value <= LIMITS[key][1]:
            problems.append((key, value) + LIMITS[key])
    return problems


# ---------------------------------------------------------------- пересечения (этап 5)

# капсулы сегментов: (имя, сегмент, начало, конец, радиус) - в нулевой позе, доли роста.
# Туловище - по две капсулы на отдел (оно шире, чем толще); голова - шар.
# 02.12.2026: таз и живот уже на 1-2 см - центры плечевых суставов по скелету OpenSim ближе к средней
# линии, свисающие руки в нулевой позе только касаются капсул
CAPSULES = [('pelvis', 'pelvis', (0, -0.030, 0.530), (0, 0.030, 0.530), 0.058),
            ('abdomen_l', 'abdomen', (0.005, 0.029, 0.600), (0.005, 0.029, 0.675), 0.055),
            ('abdomen_r', 'abdomen', (0.005, -0.029, 0.600), (0.005, -0.029, 0.675), 0.055),
            ('thorax_l', 'thorax', (0.010, 0.045, 0.695), (0.010, 0.045, 0.790), 0.060),
            ('thorax_r', 'thorax', (0.010, -0.045, 0.695), (0.010, -0.045, 0.790), 0.060),
            ('neck', 'neck', (-0.015, 0, 0.860), (-0.010, 0, 0.905), 0.028),
            ('head', 'head', (0.010, 0, 0.935), (0.010, 0, 0.935), 0.062)]
for _side, _sign in (('l', 1), ('r', -1)):
    CAPSULES += [(f'upper_arm_{_side}', f'upper_arm_{_side}', f'shoulder_{_side}', f'elbow_{_side}', 0.022),
                 (f'forearm_{_side}', f'forearm_{_side}', f'elbow_{_side}', f'wrist_{_side}', 0.017),
                 (f'hand_{_side}', f'hand_{_side}', f'wrist_{_side}', f'fingertip_{_side}', 0.014),
                 (f'thigh_{_side}', f'thigh_{_side}', f'hip_{_side}', f'knee_{_side}', 0.045),
                 (f'shank_{_side}', f'shank_{_side}', f'knee_{_side}', f'ankle_{_side}', 0.030),
                 (f'foot_{_side}', f'foot_{_side}', f'heel_{_side}', f'toe_tip_{_side}', 0.022)]
COLLISION_TOLERANCE = 0.004     # касание до 0,4 % роста не считается пересечением


def segment_chain(segment):
    chain = []
    while segment is not None:
        chain.append(segment)
        segment = SEGMENTS[segment][0]
    return chain


def collision_pairs():
    """пары капсул, которые проверяются: не соседние по скелету (родитель и ребёнок, через
    ключицу - тоже соседи) и не части одного туловища"""
    trunk = {'pelvis', 'abdomen', 'thorax', 'neck', 'head'}
    pairs = []
    for first_index, first in enumerate(CAPSULES):
        for second in CAPSULES[first_index + 1:]:
            segment_a, segment_b = first[1], second[1]
            if segment_a == segment_b or (segment_a in trunk and segment_b in trunk):
                continue
            parent_a, parent_b = SEGMENTS[segment_a][0], SEGMENTS[segment_b][0]
            if parent_a == segment_b or parent_b == segment_a:
                continue
            # плечо через ключицу примыкает к грудной клетке; бедро - к тазу и животу
            linked = {('upper_arm', 'thorax'), ('thigh', 'pelvis'), ('thigh', 'abdomen'), ('upper_arm', 'neck')}
            names = (segment_a.rsplit('_', 1)[0] if segment_a[-2:] in ('_l', '_r') else segment_a,
                     segment_b.rsplit('_', 1)[0] if segment_b[-2:] in ('_l', '_r') else segment_b)
            if names in linked or names[::-1] in linked:
                continue
            pairs.append((first, second))
    return pairs


COLLISION_PAIRS = collision_pairs()


def closest_distance(start_a, end_a, start_b, end_b):
    """наименьшее расстояние между отрезками"""
    direction_a, direction_b, between = end_a - start_a, end_b - start_b, start_a - start_b
    length_a, length_b = direction_a @ direction_a, direction_b @ direction_b
    mixed, along_a, along_b = direction_a @ direction_b, direction_a @ between, direction_b @ between
    denominator = length_a * length_b - mixed * mixed
    share_a = np.clip((mixed * along_b - length_b * along_a) / denominator, 0, 1) if denominator > 1e-12 and length_a > 1e-12 else 0.0
    share_b = np.clip((mixed * share_a + along_b) / length_b, 0, 1) if length_b > 1e-12 else 0.0
    if length_a > 1e-12:
        share_a = np.clip((mixed * share_b - along_a) / length_a, 0, 1)
    return float(np.linalg.norm(start_a + share_a * direction_a - start_b - share_b * direction_b))


def capsule_ends(capsule, frames, world, height):
    _, segment, start, end, radius = capsule
    points = zero_points_cached(height)
    rotation, origin = frames[segment]
    joint_zero = points[SEGMENTS[segment][1]][1]
    ends = []
    for spec in (start, end):
        if isinstance(spec, str):
            ends.append(world[spec])
        else:
            ends.append(origin + rotation @ (np.asarray(spec, float) * height - joint_zero))
    return ends[0], ends[1], radius * height


def collisions(frames, world, height):
    """[(капсула, капсула, глубина)] - пересечения не соседних частей тела"""
    found = []
    for first, second in COLLISION_PAIRS:
        start_a, end_a, radius_a = capsule_ends(first, frames, world, height)
        start_b, end_b, radius_b = capsule_ends(second, frames, world, height)
        depth = radius_a + radius_b - closest_distance(start_a, end_a, start_b, end_b)
        if depth > COLLISION_TOLERANCE * height:
            found.append((first[0], second[0], depth))
    return found


# ---------------------------------------------------------------- обратная кинематика

ANGLE_WEIGHT = 0.15     # ошибка направления (разность единичных векторов) в единицах роста
REST_WEIGHT = 0.02      # притяжение к исходной позе, единиц роста на радиан: свободные
                        # (лишние) степени не уходят без нужды
ANGLE_STEP = 8.0        # наибольший шаг угла за итерацию, градусы
SHIFT_STEP = 0.02       # наибольший сдвиг таза за итерацию, доли роста
BENT_START = 10.0       # начальный сгиб прямого колена и локтя, градусы


def target_segment(target):
    if target.get('balance') or target.get('no_collisions'):
        return 'pelvis'
    if 'point' in target:
        return zero_points_cached(1.0)[target['point']][0]
    return target['segment']


def chain_keys(targets, move_pelvis=False, spine=False):
    """степени свободы от сегментов целей к тазу. Без spine цепь рук обрывается на грудной
    клетке, цепь ног - на тазе; голова и шея - всегда, если цель на голове. Ключица идёт по
    ритму и в решение не входит; пальцы стопы - только если цель на них."""
    keys = []
    for target in targets:
        segment = target_segment(target)
        while segment is not None:
            if segment in ('abdomen', 'thorax') and not spine and not target.get('spine'):
                break
            for joint in JOINTS_OF.get(segment, []):
                if joint.startswith('clavicle_'):
                    continue
                if joint.startswith('toes_') and target_segment(target) != segment:
                    continue
                for row in DOFS_OF[joint]:
                    if row[0] not in keys:
                        keys.append(row[0])
            segment = SEGMENTS[segment][0]
    if move_pelvis:
        extra = [key for key, _, _, _ in ROOT] + list(ROOT_SHIFT) if move_pelvis is True else list(move_pelvis)
        keys += [key for key in extra if key not in keys]
    return keys


def centre_of_mass(world):
    """центр масс тела по сегментам (туловище и голова - середины между суставами; у рук
    центр - середина сегмента, допущение)"""
    total, weighted = 0.0, np.zeros(3)
    trunk = {'pelvis': ('pelvis', 'lumbar'), 'abdomen': ('lumbar', 'thoracic'), 'thorax': ('thoracic', 'neck'), 'head': ('head', 'vertex')}
    for name, (first, second) in trunk.items():
        weighted += MASS[name] * (world[first] + world[second]) / 2
        total += MASS[name]
    for side in ('l', 'r'):
        for name, (first, second, share) in CENTRE.items():
            point = world[f'{first}_{side}'] + (world[f'{second}_{side}'] - world[f'{first}_{side}']) * share
            weighted += MASS[name] * point
            total += MASS[name]
    return weighted / total


def support_centre(world):
    """середина опоры: среднее пяток и носков обеих стоп"""
    return np.mean([world[name] for name in ('heel_l', 'toe_tip_l', 'heel_r', 'toe_tip_r')], axis=0)


def target_position(target, frames, world):
    """точка цели: 'at' - в мире; или 'near' (точка тела) + 'offset' в осях сегмента 'frame'
    (по умолчанию - мировые оси): цель движется вместе с телом"""
    if 'near' in target:
        rotation = frames[target['frame']][0] if 'frame' in target else np.eye(3)
        return world[target['near']] + rotation @ np.asarray(target['offset'], float)
    return np.asarray(target['at'], float)


def residuals(targets, frames, world, height):
    """вектор ошибок целей (цель - текущее) в единицах роста и подробности по каждой"""
    parts, details = [], []
    for target in targets:
        weight = target.get('weight', 1.0)
        if target.get('no_collisions'):
            # глубина каждого возможного пересечения (0, если его нет): длина вектора постоянна
            depths = []
            for first, second in COLLISION_PAIRS:
                start_a, end_a, radius_a = capsule_ends(first, frames, world, height)
                start_b, end_b, radius_b = capsule_ends(second, frames, world, height)
                depths.append(max(0.0, radius_a + radius_b - closest_distance(start_a, end_a, start_b, end_b)) / height)
            parts.append(np.array(depths) * weight * 3.0)
            details.append(('collision', max(depths) * height))
            continue
        if target.get('balance'):
            over = np.asarray(target['over'], float)[:2] if 'over' in target else support_centre(world)[:2]
            error = (over - centre_of_mass(world)[:2]) / height
            parts.append(error * weight)
            details.append(('balance', np.linalg.norm(error) * height))
            continue
        if 'point' in target:
            error = (target_position(target, frames, world) - world[target['point']]) / height
            parts.append(error * weight)
            details.append(('point', np.linalg.norm(error) * height))
        else:
            rotation, _ = frames[target['segment']]
            current = rotation @ np.asarray(target['axis'], float)
            current /= np.linalg.norm(current)
            if 'direction' in target:
                desired = np.asarray(target['direction'], float)
            else:
                desired = target_position(target, frames, world) - world[target.get('from', SEGMENTS[target['segment']][1])]
            desired = desired / np.linalg.norm(desired)
            parts.append((desired - current) * ANGLE_WEIGHT * weight)
            details.append(('axis', math.degrees(math.acos(np.clip(current @ desired, -1, 1)))))
    return np.concatenate(parts), details


# второй старт решения: согнутые колени, бёдра и локти (у приседа и тянущейся руки решение
# лежит по другую сторону от прямой конечности, и от нулевой позы метод туда не доходит)
BENT_SEED = {'knee': 60.0, 'hip.flexion': 40.0, 'elbow': 60.0}


def inverse(targets, pose=None, free=None, height=1.0, root=(0.0, 0.0, 0.0), move_pelvis=False, spine=False,
            iterations=300, tolerance=0.0015, damping=0.03, seeds=True):
    """см. solve(); seeds=True - ещё один старт из согнутой позы (BENT_SEED), берётся лучший
    результат (меньшая ошибка целей, при равной - ближе к исходной позе)"""
    pose = dict(pose or {})
    keys = list(free) if free is not None else chain_keys(targets, move_pelvis, spine)
    starts = [dict(pose)]
    if seeds:
        bent = dict(pose)
        for key in keys:
            if key.startswith('knee_'):
                bent[key] = BENT_SEED['knee']
            elif key.startswith('hip_') and key.endswith('.flexion'):
                bent[key] = BENT_SEED['hip.flexion']
            elif key.startswith('elbow_'):
                bent[key] = BENT_SEED['elbow']
        if bent != pose:
            starts.append(bent)
    results = []
    for start in starts:
        solved, report = solve(targets, start, keys, height, root, iterations, tolerance, damping, rest=pose)
        error, _ = residuals(targets, *forward(solved, height, root)[:2], height)
        distance = sum(abs(solved.get(key, 0.0) - pose.get(key, 0.0)) for key in keys)
        results.append((round(float(np.linalg.norm(error)), 4), distance, solved, report))
    results.sort(key=lambda item: (item[0], item[1]))
    _, _, solved, report = results[0]
    report['starts'] = len(starts)
    return solved, report


def solve(targets, pose, keys, height=1.0, root=(0.0, 0.0, 0.0), iterations=300, tolerance=0.0015, damping=0.03, rest=None):
    """углы, при которых точки тела приходят в цели, а оси сегментов смотрят в заданных
    направлениях; углы - в пределах суставов.

    targets - список целей:
      {'point': 'wrist_r', 'at': (x, y, z)}                     точка тела в точку
      {'point': 'wrist_r', 'near': 'head', 'offset': (dx, dy, dz), 'frame': 'thorax'}
                        точка тела в точку рядом с другой точкой тела (сдвиг в осях сегмента)
      {'segment': 'foot_l', 'axis': (1, 0, 0), 'direction': d}  ось сегмента по направлению
      {'segment': 'head', 'axis': (1, 0, 0), 'at': p, 'from': 'eyes'}   ось на точку (взгляд)
      {'balance': True}  или  {'balance': True, 'over': (x, y)}  центр масс над серединой
                                                               опоры (или над точкой)
      {'no_collisions': True}  части тела не входят друг в друга (капсулы сегментов)
    у каждой цели может быть 'weight' (по умолчанию 1) и 'spine': True (тянуть и позвоночник).
    pose - исходная поза (к ней же слабо притягиваются свободные степени); free - список
    степеней, которые можно менять (по умолчанию - цепи от целей к тазу, chain_keys);
    move_pelvis - True (таз двигается и поворачивается) или список ключей таза.

    Метод - наименьшие квадраты с демпфированием по якобиану (якобиан - конечными разностями
    прямой кинематики). Пределы: после шага углы обрезаются по пределам, а степень, упёртая в
    предел и тянущая за него, на этой итерации из решения исключается.
    Возвращает (поза, отчёт): отчёт - ошибки целей (единицы height / градусы), степени на
    пределе, число итераций, достигнуты ли цели."""
    pose = dict(pose or {})
    rest = dict(rest if rest is not None else pose)
    for key in keys:
        if key in LIMITS:
            pose[key] = float(np.clip(pose.get(key, 0.0), *LIMITS[key]))
        # прямое колено или локоть - особая точка: сгиб сначала уводит конец вбок, а не
        # приближает его, и решение застревает на пределе 0°; начинаем с лёгкого сгиба
        if (key.startswith('knee_') or key.startswith('elbow_')) and pose.get(key, 0.0) < BENT_START:
            pose[key] = BENT_START

    def evaluate(current):
        frames, world, _ = forward(current, height, root)
        return residuals(targets, frames, world, height)

    def is_shift(key):
        return key in ROOT_SHIFT

    best_pose, best_norm, stall = dict(pose), float('inf'), 0
    rest_weight = REST_WEIGHT
    polish = False
    for iteration in range(iterations):
        error, details = evaluate(pose)
        norm = np.linalg.norm(error)
        if norm < best_norm - 1e-7:
            best_pose, best_norm, stall = dict(pose), norm, 0
        else:
            stall += 1
        if norm < tolerance:
            break
        if stall > 25:
            if polish:
                break
            # доводка: без притяжения к исходной позе, от лучшей найденной
            polish, rest_weight, stall, pose = True, 0.0, 0, dict(best_pose)
            continue
        # якобиан текущих значений по свободным степеням (радианы, доли роста)
        columns = []
        for key in keys:
            delta = 0.002 if is_shift(key) else 0.5
            moved = dict(pose)
            moved[key] = pose.get(key, 0.0) + (delta * height if is_shift(key) else delta)
            moved_error, _ = evaluate(moved)
            scale = delta if is_shift(key) else math.radians(delta)
            columns.append((error - moved_error) / scale)
        jacobian = np.array(columns).T
        # притяжение к исходной позе - дополнительные строки
        rest_error = np.array([rest_weight * ((rest.get(key, 0.0) - pose.get(key, 0.0)) / height if is_shift(key)
                                              else math.radians(rest.get(key, 0.0) - pose.get(key, 0.0))) for key in keys])
        full_jacobian = np.vstack([jacobian, rest_weight * np.eye(len(keys))])
        full_error = np.concatenate([error, rest_error])
        gradient = full_jacobian.T @ full_error
        active = []
        for index, key in enumerate(keys):
            if key in LIMITS:
                low, high = LIMITS[key]
                value = pose.get(key, 0.0)
                if (value <= low + 1e-6 and gradient[index] < 0) or (value >= high - 1e-6 and gradient[index] > 0):
                    continue
            active.append(index)
        if not active:
            break
        sub = full_jacobian[:, active]
        step = sub.T @ np.linalg.solve(sub @ sub.T + damping ** 2 * np.eye(sub.shape[0]), full_error)
        for value, index in zip(step, active):
            key = keys[index]
            if is_shift(key):
                change = float(np.clip(value, -SHIFT_STEP, SHIFT_STEP)) * height
            else:
                change = float(np.clip(math.degrees(value), -ANGLE_STEP, ANGLE_STEP))
            pose[key] = pose.get(key, 0.0) + change
            if key in LIMITS:
                pose[key] = float(np.clip(pose[key], *LIMITS[key]))
    error, details = evaluate(best_pose)
    at_limit = [key for key in keys if key in LIMITS and (abs(best_pose.get(key, 0.0) - LIMITS[key][0]) < 0.05 or
                                                          abs(best_pose.get(key, 0.0) - LIMITS[key][1]) < 0.05)]
    report = {'errors': details, 'at_limit': at_limit, 'iterations': iteration + 1, 'free': keys,
              'reached': all((value < 0.01 * height) if kind in ('point', 'balance', 'collision') else (value < 3.0) for kind, value in details)}
    report['collisions'] = collisions(*forward(best_pose, height, root)[:2], height)
    return best_pose, report


# ---------------------------------------------------------------- проверочные задачи обратной кинематики

def facing(degrees):
    return (math.cos(math.radians(degrees)), math.sin(math.radians(degrees)), 0.0)


def foot_targets(side, degrees, ankle, weight=0.7):
    """стопа: лодыжка в точку, подошва горизонтально, носок по направлению degrees"""
    return [{'point': f'ankle_{side}', 'at': ankle},
            {'segment': f'foot_{side}', 'axis': (0, 0, 1), 'direction': (0, 0, 1), 'weight': weight},
            {'segment': f'foot_{side}', 'axis': (1, 0, 0), 'direction': facing(degrees), 'weight': weight}]


# положение трофея (правша) по целям; x - к сетке. Значения - в долях роста и градусах
TROPHY = {
    # 02.12.2026: широкая стойка по фото пользователя (было (0,078; −0,011), (−0,111; 0,033), присед
    # 0,056: стопы почти друг за другом, между ногами статуи-гиганта робот не проходил)
    'front_ankle': (0.10, -0.05), 'front_foot': -45.0,        # передняя (левая) стопа под 45° к задней линии
    'back_ankle': (-0.28, 0.09), 'back_foot': -90.0,          # задняя (правая) параллельна задней линии
    'crouch': 0.085,                # таз ниже нулевой позы (колени согнуты)
    # корпус задан углами, а не целями: таз развёрнут на 70° от сетки, позвоночник скручен на
    # полный предел (30°) - грудь на 100°, спина частично к сетке. «Лук» при стойке боком -
    # наклон позвоночника вправо (правый бок смотрит от сетки) с небольшим прогибом назад; тот
    # же наклон поднимает левое плечо
    # (02.12.2026, статуя: наклон 20° и подъём ключицы по ритму (около 33° при руке вверх)
    # поднимали левое плечо до уровня головы - на статуе голова сливалась с плечом; теперь
    # наклон 15°, ключица 10°)
    'spine': {'pelvis.rotation': -70.0, 'lumbar.rotation': -10.0, 'thoracic.rotation': -20.0,
              'lumbar.lateral': 9.0, 'thoracic.lateral': 6.0, 'lumbar.flexion': -8.0, 'thoracic.flexion': -3.0,
              'clavicle_l.elevation': 10.0},
    'ball': (0.190, -0.033, 1.256),  # мяч немного впереди передней стопы
    # рука с ракеткой (по рисунку пользователя): плечо наружу, немного назад и вниз,
    # сгиб в локте 55° между плечом и предплечьем, предплечье вверх
    'upper_arm': (-0.55, -0.75, -0.30), 'elbow_angle': 55.0,
    # ракетка зажата в кулаке: ручка поперёк ладони (ось кисти x - к большому пальцу), не
    # продолжает предплечье; головка вверх, над затылком и чуть за ним (точка прицела - от
    # макушки в осях грудной клетки: назад, вправо, вверх)
    'racket_aim': (-0.067, -0.044, 0.300),
}
# ракетка в долях роста: длина 68,5 см при росте 1,8 м; головка 33 см
# 02.12.2026: ручка лежит на ладони, а не в плоскости кисти - ось ручки сдвинута к ладони (ось кисти y)
# на полтолщины ладони и радиус ручки (palm); иначе ручка проходила сквозь кисть и торчала с обеих сторон
RACKET = {'grip': 0.40, 'butt': 0.028, 'length': 0.381, 'head': 0.183, 'head_width': 0.144, 'palm': 0.019}


def trophy_targets(height=1.0):
    t = TROPHY
    ankle = lambda xy: (xy[0] * height, xy[1] * height, DRILLIS['ankle'] * height)
    upper = np.asarray(t['upper_arm'], float)
    upper /= np.linalg.norm(upper)
    elbow = DRILLIS['upper_arm'] * height * upper
    back = -upper
    up_perp = np.array([0, 0, 1.0]) - back[2] * back
    up_perp /= np.linalg.norm(up_perp)
    fore = math.cos(math.radians(t['elbow_angle'])) * back + math.sin(math.radians(t['elbow_angle'])) * up_perp
    wrist = elbow + DRILLIS['forearm'] * height * fore
    ball = tuple(np.asarray(t['ball']) * height)
    return (foot_targets('l', t['front_foot'], ankle(t['front_ankle'])) + foot_targets('r', t['back_foot'], ankle(t['back_ankle'])) +
            [{'balance': True},
             # рука с мячом прямая и смотрит на мяч (точка для пальцев была ближе длины руки,
             # и рука сгибалась в локте)
             {'segment': 'upper_arm_l', 'axis': (0, 0, -1), 'at': ball, 'from': 'shoulder_l'},
             {'segment': 'forearm_l', 'axis': (0, 0, -1), 'at': ball, 'from': 'elbow_l'},
             {'segment': 'hand_l', 'axis': (0, 0, -1), 'at': ball, 'from': 'wrist_l', 'weight': 0.5},
             {'point': 'elbow_r', 'near': 'shoulder_r', 'offset': tuple(elbow), 'frame': 'thorax', 'weight': 0.6},
             {'point': 'wrist_r', 'near': 'shoulder_r', 'offset': tuple(wrist), 'frame': 'thorax'},
             {'segment': 'hand_r', 'axis': (1, 0, 0), 'near': 'vertex', 'offset': tuple(np.asarray(t['racket_aim']) * height),
              'frame': 'thorax', 'from': 'wrist_r', 'weight': 0.6},
             # 02.12.2026 (замечание пользователя): ладонь с ракеткой смотрит вперёд, туда же, куда грудь, -
             # сзади видна тыльная сторона кисти, а не пальцы на ручке (ладонь - ось кисти y)
             {'segment': 'hand_r', 'axis': (0, 1, 0), 'near': 'wrist_r', 'offset': (height, 0, 0), 'frame': 'thorax',
              'from': 'wrist_r', 'weight': 0.5},
             {'segment': 'head', 'axis': (1, 0, 0), 'at': ball, 'from': 'eyes', 'weight': 0.5}]), ball


def racket(frames, world, height):
    """ракетка в кулаке правой руки: кулак, торец ручки, верх ручки, центр и верх обода,
    ось вдоль ракетки и нормаль струн (ручка - по оси кисти x, струны - по ладони)"""
    rotation, _ = frames['hand_r']
    along, face = rotation @ np.array([1.0, 0, 0]), rotation @ np.array([0, 1.0, 0])
    fist = world['wrist_r'] + (world['fingertip_r'] - world['wrist_r']) * RACKET['grip'] + face * RACKET['palm'] * height
    butt = fist - along * RACKET['butt'] * height
    tip = butt + along * RACKET['length'] * height
    centre = tip - along * RACKET['head'] * height / 2
    return {'fist': fist, 'butt': butt, 'throat': tip - along * RACKET['head'] * height, 'centre': centre, 'tip': tip,
            'along': along, 'face': face}


def angle_between(first, second):
    return math.degrees(math.acos(np.clip(unit_vector(first) @ unit_vector(second), -1, 1)))


def unit_vector(vector):
    vector = np.asarray(vector, float)
    return vector / np.linalg.norm(vector)


def azimuth(vector):
    return math.degrees(math.atan2(vector[1], vector[0]))


def trophy_rules(pose, height, ball):
    """правила положения трофея (описание пользователя) - измерения и проверка:
    [(правило, измерено, ожидается, выполнено)]"""
    frames, world, full = forward(pose, height)
    rules = []
    chest = frames['thorax'][0] @ np.array([1.0, 0, 0])
    hips = frames['pelvis'][0] @ np.array([1.0, 0, 0])
    chest_azimuth, hips_azimuth = azimuth(chest), azimuth(hips)
    rules.append(('корпус боком к сетке, спина частично к сетке: куда смотрит грудь (0° - на сетку)',
                  f'{chest_azimuth:.0f}°', 'от −90° до −120°', -120 <= chest_azimuth <= -90))
    rules.append(('скручивание: таз развёрнут меньше плеч', f'таз {hips_azimuth:.0f}°, разница {hips_azimuth - chest_azimuth:.0f}°',
                  'разница 20–60° (предел позвоночника 30°)', 20 <= hips_azimuth - chest_azimuth <= 60))
    shoulders = world['shoulder_l'] - world['shoulder_r']
    tilt = math.degrees(math.atan2(shoulders[2], np.hypot(shoulders[0], shoulders[1])))
    rules.append(('линия плеч: левое плечо выше', f'{tilt:.0f}°', '15–40°', 15 <= tilt <= 40))
    knees = (full.get('knee_l.flexion', 0), full.get('knee_r.flexion', 0))
    rules.append(('колени согнуты', f'левое {knees[0]:.0f}°, правое {knees[1]:.0f}°', '20–70°', all(20 <= value <= 70 for value in knees)))
    shoulder_mid = (world['shoulder_l'] + world['shoulder_r']) / 2
    bow = (world['pelvis'][0] - shoulder_mid[0]) / height * 180
    lean = math.degrees(math.atan2(shoulder_mid[0] - world['pelvis'][0], shoulder_mid[2] - world['pelvis'][2]))
    rules.append(('«лук»: таз подан к корту, плечи отклонены назад', f'таз впереди плеч на {bow:.0f} см, наклон корпуса назад {-lean:.0f}°',
                  'таз впереди плеч, наклон назад 5–25°', bow > 0 and 5 <= -lean <= 25))
    upper_l, fore_l = world['elbow_l'] - world['shoulder_l'], world['wrist_l'] - world['elbow_l']
    rules.append(('левая рука вытянута вверх', f'плечо {angle_between(upper_l, (0, 0, 1)):.0f}° от вертикали, сгиб в локте {full.get("elbow_l.flexion", 0):.0f}°',
                  'до 25° от вертикали, локоть почти прямой (до 15°)', angle_between(upper_l, (0, 0, 1)) <= 25 and full.get('elbow_l.flexion', 0) <= 15))
    upper_r, fore_r = world['elbow_r'] - world['shoulder_r'], world['wrist_r'] - world['elbow_r']
    elbow_angle = 180 - full.get('elbow_r.flexion', 0)
    elbow_drop = (world['shoulder_r'][2] - world['elbow_r'][2]) / height * 180
    rules.append(('правая рука согнута, локоть ниже плеча (рисунок пользователя)', f'угол в локте {elbow_angle:.0f}°, локоть ниже плеча на {elbow_drop:.0f} см',
                  'угол 45–100°, локоть ниже плеча', 45 <= elbow_angle <= 100 and elbow_drop > 0))
    stick = racket(frames, world, height)
    back = -(frames['thorax'][0] @ np.array([1.0, 0, 0]))
    behind = (stick['centre'] - world['head']) @ back / height * 180
    rules.append(('ракетка: головка вверх, за головой, не продолжение руки',
                  f'{angle_between(stick["along"], (0, 0, 1)):.0f}° от вертикали, к предплечью {angle_between(stick["along"], fore_r):.0f}°, центр обода за головой на {behind:.0f} см',
                  'до 45° от вертикали, к предплечью 45–100°, за головой', angle_between(stick['along'], (0, 0, 1)) <= 45 and
                  45 <= angle_between(stick['along'], fore_r) <= 100 and behind > 0))
    ahead = (np.asarray(ball)[0] - world['toe_tip_l'][0]) / height * 180
    rules.append(('мяч немного впереди передней ноги', f'впереди носка на {ahead:.0f} см', '0–30 см', 0 <= ahead <= 30))
    front = world['toe_tip_l'] - world['heel_l']
    back_foot = world['toe_tip_r'] - world['heel_r']
    front_angle = angle_between(front[:2], (0, -1)) if front[1] < 0 else angle_between(front[:2], (0, 1))
    back_angle = min(angle_between(back_foot[:2], (0, 1)), angle_between(back_foot[:2], (0, -1)))
    rules.append(('передняя стопа под 45° к задней линии, задняя - параллельно', f'передняя {front_angle:.0f}°, задняя {back_angle:.0f}°',
                  'передняя 35–55°, задняя до 10°', 35 <= front_angle <= 55 and back_angle <= 10))
    offset = np.linalg.norm(centre_of_mass(world)[:2] - support_centre(world)[:2]) / height * 180
    rules.append(('равновесие: центр масс над серединой опоры', f'{offset:.1f} см', 'до 3 см', offset <= 3))
    hits = collisions(frames, world, height)
    rules.append(('части тела не входят друг в друга', ', '.join(f'{first}–{second}' for first, second, _ in hits) or 'нет', 'нет', not hits))
    outside = check(pose)
    rules.append(('все углы в пределах суставов', ', '.join(key for key, *_ in outside) or 'да', 'да', not outside))
    return rules


def trophy_pose(height=1.0):
    """положение трофея: корпус - углами (TROPHY['spine']), руки, ноги, голова и положение таза -
    обратной кинематикой. Сначала рука с ракеткой отдельно (её цели - относительно плеча),
    затем всё остальное от этого старта (одним решением метод застревает в углу пределов плеча)"""
    targets, ball = trophy_targets(height)
    start = dict(TROPHY['spine'])
    start.update({'pelvis.z': -TROPHY['crouch'] * height, 'shoulder_r.flexion': -30.0, 'shoulder_r.abduction': 70.0,
                  'shoulder_r.rotation': -70.0, 'elbow_r.flexion': 110.0, 'shoulder_l.abduction': 150.0})
    arm_targets = [target for target in targets if target.get('point') in ('elbow_r', 'wrist_r')]
    arm, _ = inverse(arm_targets, height=height, pose=start)
    start.update({key: value for key, value in arm.items() if key.startswith(('shoulder_r', 'elbow_r'))})
    # голова и шея на мяч - сначала только поворотом и запрокидыванием (с наклоном вбок метод
    # добирал взгляд наклоном головы к плечу, оба на пределе); затем голова выравнивается:
    # ось «влево» горизонтальна (корпус наклонён вправо, а на образцах голова прямая) - наклон
    # шеи и головы вбок компенсирует наклон корпуса
    free = [key for key in chain_keys(targets) if key not in ('neck.lateral', 'head.lateral')] + ['pelvis.x', 'pelvis.y']
    pose, report = inverse(targets, height=height, pose=start, free=free)
    frames, world, _ = forward(pose, height)
    level = np.cross([0, 0, 1.0], np.asarray(ball, float) - world['eyes'])
    targets = targets + [{'segment': 'head', 'axis': (0, 1, 0), 'direction': tuple(level / np.linalg.norm(level)), 'weight': 0.4}]
    pose, report = inverse(targets, height=height, pose=pose, free=free + ['neck.lateral', 'head.lateral'])
    return pose, report, targets, ball


def ik_cases(height=180.0):
    """проверочные задачи: [(название, поза, отчёт, цели, вид, подписи)]"""
    _, zero, _ = forward({}, height)
    cases = []
    for title, targets, kwargs, view in (
            ('кисть вперёд на уровне груди', [{'point': 'wrist_r', 'at': (0.25 * height, -0.11 * height, 0.75 * height)}], {}, [0, -1.0, 0]),
            ('кисть вверх над головой', [{'point': 'wrist_r', 'at': (0.03 * height, -0.13 * height, 1.178 * height)}], {}, [1.0, -0.3, 0.1]),
            ('недостижимая точка', [{'point': 'wrist_r', 'at': (0.53 * height, -0.13 * height, 0.817 * height)}], {}, [0, -1.0, 0]),
            ('стопа на ступень 40 см', [{'point': 'ankle_l', 'at': (0.21 * height, 0.05 * height, (0.222 + DRILLIS['ankle']) * height)}] +
             foot_targets('l', 0.0, (0.21 * height, 0.05 * height, (0.222 + DRILLIS['ankle']) * height))[1:], {}, [0, 1.0, 0]),
            ('присед на 30 см: стопы на месте, равновесие', [{'point': 'ankle_l', 'at': zero['ankle_l']}, {'point': 'ankle_r', 'at': zero['ankle_r']},
                                                              {'balance': True}] + foot_targets('l', 0.0, zero['ankle_l'])[1:] + foot_targets('r', 0.0, zero['ankle_r'])[1:],
             {'pose': {'pelvis.z': -0.1667 * height}, 'move_pelvis': ['pelvis.x', 'pelvis.tilt'], 'spine': True}, [0, 1.0, 0])):
        pose, report = inverse(targets, height=height, **kwargs)
        cases.append((title, pose, report, targets, view))
    pose, report, targets, _ = trophy_pose(height)
    cases.append(('положение трофея по целям', pose, report, targets, [1.0, -1.0, 0.3]))
    return cases


def summary(report, height):
    points = [value for kind, value in report['errors'] if kind in ('point', 'balance')]
    axes = [value for kind, value in report['errors'] if kind == 'axis']
    text = f'точки до {max(points):.1f} см' if points else ''
    if axes:
        text += f', оси до {max(axes):.1f}°'
    if report['at_limit']:
        text += '\nна пределе: ' + ', '.join(report['at_limit'][:6]) + (' …' if len(report['at_limit']) > 6 else '')
    return ('цели достигнуты: ' if report['reached'] else 'не все цели: ') + text


def ik_figure(out_path, height=180.0):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from make_site_statue_pose import camera
    cases = ik_cases(height)
    figure_handle, axes = plt.subplots(2, 3, figsize=(19, 16))
    for axis, (title, pose, report, targets, view) in zip(axes.ravel(), cases):
        project = camera(view, None if title != 'положение трофея по целям' else 2.6 * height)
        frames, world, _ = forward(pose, height)
        render(axis, frames, world, project, height, alpha=0.45)
        for target in targets:
            if 'point' in target:
                goal = project(target_position(target, frames, world))
                axis.plot(goal[0], goal[1], '*', color='#1e8449', ms=16, mec='#0b5345')
            if target.get('balance'):
                centre, support = centre_of_mass(world), support_centre(world)
                top, bottom = project(centre), project(np.array([centre[0], centre[1], 0.0]))
                axis.plot([top[0], bottom[0]], [top[1], bottom[1]], color='#8e44ad', lw=1.2, ls=':')
                axis.plot(top[0], top[1], 'o', color='#8e44ad', ms=7)
                spot = project(support)
                axis.plot(spot[0], spot[1], 'x', color='#8e44ad', ms=9, mew=2)
        if 'ступень' in title:
            step = [project(np.array(corner) * height) for corner in ((0.1, 0.0, 0), (0.33, 0.0, 0), (0.33, 0.0, 0.222), (0.1, 0.0, 0.222), (0.1, 0.0, 0))]
            axis.plot([point[0] for point in step], [point[1] for point in step], color='#7f8c8d', lw=2)
        ground = [project(np.array([value, 0.0, 0.0]) * height) for value in (-0.45, 0.6)]
        axis.plot([ground[0][0], ground[1][0]], [ground[0][1], ground[1][1]], color='#7f8c8d', lw=1)
        axis.set_title(title + '\n' + summary(report, height), fontsize=9)
        axis.autoscale_view()
    figure_handle.text(0.01, 0.004, 'звёзды - цели точек; фиолетовое - центр масс, его проекция на землю и середина опоры (×). '
                       'Рост 180 см. Виды: сбоку - вперёд направо или налево по стрелке оси x камеры.', fontsize=9)
    figure_handle.tight_layout(rect=(0, 0.012, 1, 1))
    figure_handle.savefig(out_path, dpi=75)
    return cases


# ---------------------------------------------------------------- страница с ползунками (этап 6)

JOINT_NAMES = {'lumbar': 'Поясница (L5/S1)', 'thoracic': 'Грудной отдел (T12/L1)', 'neck': 'Шея (C7)', 'head': 'Голова',
               'clavicle': 'Ключица', 'shoulder': 'Плечо', 'elbow': 'Локоть', 'forearm': 'Предплечье', 'wrist': 'Запястье',
               'hip': 'Тазобедренный', 'knee': 'Колено', 'ankle': 'Голеностоп', 'toes': 'Пальцы стопы'}


def viewer_data(height=180.0):
    """всё, что нужно странице: скелет, степени свободы, капсулы, массы, готовые позы"""
    points = zero_points(height)
    joints = []
    neuter, feminine = ('shoulder', 'forearm', 'wrist', 'knee'), ('clavicle',)
    for joint, parent, child, _ in JOINTS:
        base, side = (joint[:-2], joint[-1]) if joint[-2:] in ('_l', '_r') else (joint, '')
        if base == 'toes':
            label = 'Пальцы ' + ('левой' if side == 'l' else 'правой') + ' стопы'
        elif side:
            word = 'лев' if side == 'l' else 'прав'
            label = JOINT_NAMES[base] + ' ' + word + ('ое' if base in neuter else 'ая' if base in feminine else ('ый' if side == 'r' else 'ый'))
        else:
            label = JOINT_NAMES[base]
        joints.append({'name': joint, 'parent': parent, 'child': child, 'label': label})
    capsules = []
    for name, segment, start, end, radius in CAPSULES:
        capsules.append({'name': name, 'segment': segment, 'radius': radius * height,
                         'ends': [spec if isinstance(spec, str) else [value * height for value in spec] for spec in (start, end)]})
    pairs = [[CAPSULES.index(first), CAPSULES.index(second)] for first, second in COLLISION_PAIRS]
    presets = {'Нулевая': {}, 'Проверка знаков': CHECK_POSE}
    for title, pose, report, _, _ in ik_cases(height):
        if report['reached'] or 'трофея' in title:
            presets[title[0].upper() + title[1:]] = {key: round(value, 2) for key, value in pose.items() if abs(value) > 0.01}
    return {
        'height': height,
        'dofs': [{'key': key, 'joint': joint, 'name': name, 'axis': axis, 'sign': sign, 'low': low, 'high': high, 'label': label}
                 for key, joint, name, axis, sign, low, high, label, _ in DOFS],
        'root': [{'key': key, 'axis': axis, 'sign': sign, 'label': label} for key, axis, sign, label in ROOT],
        'joints': joints,
        'segments': [[name, parent, origin] for name, (parent, origin) in SEGMENTS.items()],
        'points': {name: [segment, [round(float(value), 4) for value in position]] for name, (segment, position) in points.items()},
        'rhythm': {'start': RHYTHM_START, 'factor': RHYTHM},
        'mass': MASS, 'centre': {name: list(spec) for name, spec in CENTRE.items()},
        'capsules': capsules, 'pairs': pairs, 'tolerance': COLLISION_TOLERANCE * height,
        'foot_breadth': DRILLIS['foot_breadth'] * height, 'bones': BONES, 'presets': presets,
        'racket': {key: value * (height if key != 'grip' else 1.0) for key, value in RACKET.items()},
    }


SKELETON_DATA = 'data/human_skeleton.json'     # кости по сегментам (human_skeleton.py), рост 180 см


def viewer_page(out_path, height=180.0):
    import json, os
    folder = os.path.dirname(os.path.abspath(__file__))
    template = open(os.path.join(folder, 'human_pose_viewer.html'), encoding='utf-8').read()
    data = viewer_data(height)
    skeleton = os.path.join(folder, SKELETON_DATA)
    if os.path.exists(skeleton) and height == 180.0:
        with open(skeleton) as handle:
            data['skeleton'] = json.load(handle)
    data = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    with open(out_path, 'w', encoding='utf-8') as handle:
        handle.write(template.replace('/*DATA*/null', data))


def draw_racket(axis, frames, world, project, height, ball=None):
    """ракетка линиями (ручка, горло, обод, струны) и мяч"""
    stick = racket(frames, world, height)
    along, face = stick['along'], stick['face']
    across = np.cross(face, along)
    half_length, half_width = RACKET['head'] * height / 2, RACKET['head_width'] * height / 2

    def line(points, **style):
        flat = [project(point) for point in points]
        axis.plot([point[0] for point in flat], [point[1] for point in flat], **style)
    line([stick['butt'], stick['throat']], color='#222222', lw=2.4)
    angles = np.linspace(0, 2 * np.pi, 49)
    line([stick['centre'] + along * math.cos(angle) * half_length + across * math.sin(angle) * half_width for angle in angles], color='#222222', lw=2)
    for share in np.linspace(-0.8, 0.8, 7):
        reach = math.sqrt(1 - share * share)
        line([stick['centre'] + across * share * half_width + along * sign * reach * half_length * 0.95 for sign in (-1, 1)], color='#777777', lw=0.6)
        line([stick['centre'] + along * share * half_length + across * sign * reach * half_width * 0.95 for sign in (-1, 1)], color='#777777', lw=0.6)
    if ball is not None:
        spot = project(np.asarray(ball, float))
        axis.plot(spot[0], spot[1], 'o', color='#c9d400', mec='#6b7000', ms=9)


def trophy_figure(out_path, photos, height=180.0):
    """этап 7: положение трофея рядом с образцами и таблица правил"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from PIL import Image
    from make_site_statue_pose import camera
    pose, report, targets, ball = trophy_pose(height)
    frames, world, _ = forward(pose, height)
    rules = trophy_rules(pose, height, ball)
    figure_handle = plt.figure(figsize=(20, 19))
    grid = figure_handle.add_gridspec(3, 4, height_ratios=[1, 1, 0.55])
    views = [('с боковой линии (грудь к зрителю), как образец 1', [0.35, -1.0, 0.1]),
             ('сзади-справа, как образец 2', [-1.0, -0.45, 0.2]),
             ('со стороны сетки', [1.0, 0.0, 0.05]), ('сверху', [0.001, 0.0, 1.0])]
    for index, path in enumerate(photos):
        axis = figure_handle.add_subplot(grid[0, index * 2:index * 2 + 2] if len(photos) == 2 else grid[0, index])
        axis.imshow(Image.open(path).convert('RGB'))
        axis.set_title(f'образец {index + 1}', fontsize=10)
        axis.axis('off')
    for index, (title, direction) in enumerate(views):
        axis = figure_handle.add_subplot(grid[1, index])
        project = camera(direction, None if direction[2] > 0.9 else 2.8 * height)
        render(axis, frames, world, project, height, bones=False, alpha=0.75)
        draw_racket(axis, frames, world, project, height, ball)
        base = [project(np.array([value, 0.0, 0.0])) for value in (-60.0, 80.0)]
        axis.plot([base[0][0], base[1][0]], [base[0][1], base[1][1]], color='#2e8b57', lw=1)
        axis.set_title(title, fontsize=10)
        axis.autoscale_view()
    axis = figure_handle.add_subplot(grid[2, :])
    axis.axis('off')
    lines = [f"{'✓' if ok else '✗'}  {rule}: {measured} (ожидается {expected})" for rule, measured, expected, ok in rules]
    axis.text(0.0, 1.0, '\n'.join(lines), va='top', fontsize=10.5, family='DejaVu Sans')
    figure_handle.tight_layout()
    figure_handle.savefig(out_path, dpi=70)
    return pose, rules


# ---------------------------------------------------------------- объём для рисунка

def body_model(frames, world, height=1.0):
    """простые формы на сегментах (доли роста): трубки, эллипсоиды, коробки"""
    from make_site_statue_pose import Model, unit
    model = Model()
    scale = height
    # туловище: сечения от низа таза до основания шеи, оси - по сегментам
    sections = []
    for segment, point, lift, half_width, half_depth in (('pelvis', 'pelvis', -0.045, 0.085, 0.060), ('pelvis', 'pelvis', 0.010, 0.095, 0.062),
                                                         ('abdomen', 'lumbar', 0.020, 0.078, 0.055), ('thorax', 'thoracic', 0.000, 0.084, 0.060),
                                                         ('thorax', 'thoracic', 0.070, 0.092, 0.064), ('thorax', 'thoracic', 0.130, 0.098, 0.058),
                                                         ('thorax', 'thoracic', 0.170, 0.050, 0.040)):
        rotation, _ = frames[segment]
        center = world[point] + rotation @ np.array([0.022 if segment != 'pelvis' else 0.0, 0, lift]) * scale
        sections.append((center, rotation @ np.array([0, 1.0, 0]), rotation @ np.array([1.0, 0, 0]), half_width * scale, half_depth * scale))
    model.loft(sections, 'torso')
    rotation, _ = frames['neck']
    model.tube([world['neck'] + rotation @ np.array([0.02, 0, 0]) * scale, world['head'] + rotation @ np.array([0.01, 0, 0]) * scale],
               [0.028 * scale, 0.026 * scale], 'head')
    rotation, _ = frames['head']
    head_center = world['vertex'] + rotation @ np.array([0.012, 0, -0.068]) * scale
    model.ellipsoid(head_center, [rotation[:, 0], rotation[:, 1], rotation[:, 2]], [0.055 * scale, 0.043 * scale, 0.068 * scale], 'head')
    model.block(world['eyes'] + rotation @ np.array([0.0, 0, -0.025]) * scale, world['eyes'] + rotation @ np.array([0.022, 0, -0.03]) * scale,
                rotation[:, 2], 0.012 * scale, 0.022 * scale, 'head', 0.6)
    for side in ('l', 'r'):
        group_arm = 'arm_ball' if side == 'l' else 'arm_racket'
        model.tube([world[f'clavicle_{side}'], world[f'shoulder_{side}']], [0.012 * scale, 0.014 * scale], 'torso', 8, 2)
        model.ellipsoid(world[f'shoulder_{side}'], list(frames[f'upper_arm_{side}'][0].T), [0.030 * scale] * 3, group_arm, 6, 10)
        model.tube([world[f'shoulder_{side}'], world[f'elbow_{side}']], [0.026 * scale, 0.019 * scale], group_arm)
        model.tube([world[f'elbow_{side}'], world[f'wrist_{side}']], [0.019 * scale, 0.013 * scale], group_arm)
        rotation, _ = frames[f'hand_{side}']
        model.block(world[f'wrist_{side}'], world[f'fingertip_{side}'], rotation @ np.array([1.0, 0, 0]), 0.045 * scale, 0.016 * scale, group_arm, 0.8)
        model.tube([world[f'hip_{side}'], world[f'knee_{side}']], [0.046 * scale, 0.030 * scale], 'legs')
        model.tube([world[f'knee_{side}'], world[f'ankle_{side}']], [0.030 * scale, 0.016 * scale], 'legs')
        rotation, _ = frames[f'foot_{side}']
        up = rotation @ np.array([0, 0, 1.0])
        model.block(world[f'heel_{side}'] + up * 0.018 * scale, world[f'toes_{side}'] + up * 0.016 * scale, up,
                    DRILLIS['foot_breadth'] * scale, 0.040 * scale, 'shoes', 0.9)
        rotation, _ = frames[f'toes_{side}']
        up = rotation @ np.array([0, 0, 1.0])
        model.block(world[f'toes_{side}'] + up * 0.010 * scale, world[f'toe_tip_{side}'] + up * 0.008 * scale, up,
                    DRILLIS['foot_breadth'] * 0.9 * scale, 0.020 * scale, 'shoes', 0.7)
    return model


BONES = [('pelvis', 'lumbar'), ('lumbar', 'thoracic'), ('thoracic', 'neck'), ('neck', 'head'), ('head', 'vertex')]
for _side in ('l', 'r'):
    BONES += [('pelvis', f'hip_{_side}'), (f'hip_{_side}', f'knee_{_side}'), (f'knee_{_side}', f'ankle_{_side}'),
              (f'ankle_{_side}', f'heel_{_side}'), (f'ankle_{_side}', f'toes_{_side}'), (f'toes_{_side}', f'toe_tip_{_side}'),
              ('thoracic', f'clavicle_{_side}'), (f'clavicle_{_side}', f'shoulder_{_side}'), (f'shoulder_{_side}', f'elbow_{_side}'),
              (f'elbow_{_side}', f'wrist_{_side}'), (f'wrist_{_side}', f'fingertip_{_side}')]

# поза проверки знаков: каждая степень видна отдельно
CHECK_POSE = {'shoulder_l.abduction': 90, 'shoulder_r.flexion': 90, 'elbow_r.flexion': 90, 'forearm_r.pronation': 80,
              'hip_l.flexion': 60, 'knee_l.flexion': 90, 'ankle_l.dorsiflexion': 15,
              'thoracic.rotation': 20, 'head.rotation': 30, 'wrist_l.flexion': 40}


# ---------------------------------------------------------------- рисунок и таблица

def proportions(height=1.0):
    """[(мера, модель, источник, источник-имя)] в долях роста"""
    _, world, _ = forward({}, height)
    rows = []
    for name, key in (('макушка', 'vertex'), ('подбородок', 'chin'), ('плечевой сустав', 'shoulder_l'), ('локоть', 'elbow_l'),
                      ('запястье', 'wrist_l'), ('кончики пальцев', 'fingertip_l'), ('тазобедренный сустав', 'hip_l'),
                      ('колено', 'knee_l'), ('лодыжка', 'ankle_l')):
        source = DRILLIS[{'shoulder_l': 'shoulder', 'elbow_l': 'elbow', 'wrist_l': 'wrist', 'fingertip_l': 'fingertip',
                          'hip_l': 'hip', 'knee_l': 'knee', 'ankle_l': 'ankle'}.get(key, key)]
        rows.append((f'высота: {name}', world[key][2] / height, source, 'Drillis & Contini'))
    length = lambda first, second: np.linalg.norm(world[first] - world[second]) / height
    rows += [('плечо (плечевой сустав - локоть)', length('shoulder_l', 'elbow_l'), DRILLIS['upper_arm'], 'Drillis & Contini'),
             ('предплечье', length('elbow_l', 'wrist_l'), DRILLIS['forearm'], 'Drillis & Contini'),
             ('кисть', length('wrist_l', 'fingertip_l'), DRILLIS['hand'], 'Drillis & Contini'),
             ('бедро', length('hip_l', 'knee_l'), DE_LEVA['thigh'] / DE_LEVA_STATURE, 'de Leva'),
             ('голень', length('knee_l', 'ankle_l'), DE_LEVA['shank'] / DE_LEVA_STATURE, 'de Leva'),
             ('стопа (пятка - носок)', (world['toe_tip_l'][0] - world['heel_l'][0]) / height, DE_LEVA['foot'] / DE_LEVA_STATURE, 'de Leva'),
             ('ширина плеч', length('shoulder_l', 'shoulder_r'), DRILLIS['shoulder_width'], 'Drillis & Contini')]
    return rows


def render(axis, frames, world, project, height, bones=True, alpha=0.55):
    """тело простыми формами, кости и точки суставов на оси matplotlib"""
    from matplotlib.collections import PolyCollection
    from make_site_statue_pose import COLOURS
    model = body_model(frames, world, height)
    polygons, depths, faces, edges = [], [], [], []
    for corners, group in model.quads:
        projected = [project(point) for point in corners]
        polygons.append([(x_value, y_value) for x_value, y_value, _ in projected])
        depths.append(np.mean([depth for _, _, depth in projected]))
        colour = np.array(COLOURS[group]) / 255
        faces.append(tuple(1 - (1 - colour) * 0.18) + (alpha,))
        edges.append(tuple(colour) + (0.5,))
    order = np.argsort(depths)
    axis.add_collection(PolyCollection([polygons[index] for index in order], facecolors=[faces[index] for index in order],
                                       edgecolors=[edges[index] for index in order], linewidths=0.4))
    if bones:
        for first, second in BONES:
            start, end = project(world[first]), project(world[second])
            axis.plot([start[0], end[0]], [start[1], end[1]], color='#111111', lw=1.6)
        for point in world.values():
            spot = project(point)
            axis.plot(spot[0], spot[1], 'o', color='#c0392b', ms=3)
    axis.set_aspect('equal')
    axis.grid(alpha=0.2)
    axis.tick_params(labelsize=7)


def figure(out_path, height=180.0):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    from make_site_statue_pose import COLOURS, camera

    def draw(axis, frames, world, project, bones=True):
        render(axis, frames, world, project, height, bones)

    def guides(axis, x_left, x_right):
        for key, label in (('vertex', 'макушка 1,000'), ('chin', 'подбородок 0,870'), ('shoulder', 'плечо 0,818'), ('elbow', 'локоть 0,630'),
                           ('hip', 'тазобедренный 0,530'), ('wrist', 'запястье 0,485'), ('fingertip', 'пальцы 0,377'),
                           ('knee', 'колено 0,285'), ('ankle', 'лодыжка 0,039')):
            level = DRILLIS[key] * height
            axis.plot([x_left, x_right], [level, level], color='#2e8b57', lw=0.7, ls='--')
            axis.text(x_right + 1, level, label, fontsize=7, color='#2e8b57', va='center')

    zero_frames, zero_world, _ = forward({}, height)
    check_frames, check_world, check_pose = forward(CHECK_POSE, height)
    figure_handle, axes = plt.subplots(2, 3, figsize=(19, 17))
    axes = axes.ravel()
    views = [('нулевая поза: спереди; пунктир - высоты по Drillis & Contini', camera([1.0, 0, 0]), True),
             ('нулевая поза: сбоку (слева, вперёд - влево)', camera([0, 1.0, 0]), True),
             ('нулевая поза: в три четверти', camera([1.0, 0.8, 0.3], 2.6 * height), False),
             ('поза проверки знаков: спереди', camera([1.0, 0, 0]), False),
             ('поза проверки: сбоку (слева, вперёд - влево)', camera([0, 1.0, 0]), False),
             ('поза проверки: сверху (вперёд - вниз)', camera([0.001, 0, 1.0]), False)]
    for index, (axis, (title, project, with_guides)) in enumerate(zip(axes, views)):
        frames, world = (zero_frames, zero_world) if index < 3 else (check_frames, check_world)
        draw(axis, frames, world, project)
        if with_guides:
            guides(axis, -0.32 * height, 0.32 * height)
        axis.set_title(title, fontsize=10)
        axis.autoscale_view()
    check_text = ', '.join(f'{key} {value:g}°' for key, value in CHECK_POSE.items())
    figure_handle.text(0.01, 0.005, 'поза проверки: ' + check_text + f'; ключица по ритму: л {check_pose["clavicle_l.elevation"]:.0f}°, '
                       f'п {check_pose["clavicle_r.elevation"]:.0f}°. Рост {height:g}, оси: x вперёд, y влево, z вверх.', fontsize=9)
    figure_handle.tight_layout(rect=(0, 0.015, 1, 1))
    figure_handle.savefig(out_path, dpi=75)


def table():
    print(f'{"мера":38s} {"модель":>8s} {"источник":>9s} {"разница":>8s}  источник')
    for name, model_value, source_value, source in proportions():
        print(f'{name:38s} {model_value:8.3f} {source_value:9.3f} {100 * (model_value / source_value - 1):+7.1f}%  {source}')
    print()
    print(f'степеней свободы: {len(DOFS)} в суставах + 6 у таза (положение и поворот)')
    for key, _, _, axis, sign, low, high, label, _ in DOFS:
        print(f'  {key:26s} {low:5.0f} … {high:4.0f}  ось {axis} знак {sign:+d}  {label}')
    print('проверка позы проверки знаков:', check(CHECK_POSE) or 'все углы в пределах')


if __name__ == '__main__':
    if sys.argv[1] == '--table':
        table()
    elif sys.argv[1] == '--figure':
        figure(sys.argv[2])
    elif sys.argv[1] == '--trophy':
        _, rules = trophy_figure(sys.argv[2], sys.argv[3:])
        print(sum(ok for *_, ok in rules), 'из', len(rules), 'правил выполнено')
    elif sys.argv[1] == '--viewer':
        viewer_page(sys.argv[2])
    elif sys.argv[1] == '--ik-figure':
        for title, pose, report, _, _ in ik_figure(sys.argv[2]):
            print(title, '|', summary(report, 180.0).replace('\n', ' | '))
            print('   ', ', '.join(f'{key} {value:.0f}' for key, value in pose.items() if abs(value) > 0.5))
