"""Скелеты для карты «Inferno» (make_map_inferno.py): свой гигантский рогатый демон и мелкие
скелеты - модели из цилиндров и искажённых сфер (make_props), материал bone (v_bone, свет по
вершинам q3map). Ни один персонаж Doom не повторяется: у гиганта длинный череп с двумя парами
рогов, четыре пары рёбер-дуг над землёй, хвост из позвонков, руки и ноги с когтями.

place_all(isl, props, lay) - ставит гиганта (lay.SKELETON) с коллизией (черепа, грудной клетки,
таза - как в inferno_balance.skeleton_parts) и тенями; мелкие скелеты без коллизии.
"""
import math
import numpy as np

MATERIAL = 'bone'


class Frame:
    """поворот вокруг вертикали и перенос: локальные (x вперёд к голове, y влево, z вверх) ->
    мировые."""

    def __init__(self, origin, angle, ground):
        self.origin = np.array([origin[0], origin[1], ground], float)
        radians = math.radians(angle)
        self.forward = np.array([math.cos(radians), math.sin(radians), 0.0])
        self.left = np.array([-math.sin(radians), math.cos(radians), 0.0])

    def __call__(self, x, y, z):
        return self.origin + self.forward * x + self.left * y + np.array([0, 0, z])


def blob(props, mesh, center, radii, seed, level=2, roughness=0.12, squash=None):
    """искажённая сфера (кость, череп, сустав)."""
    vertices, faces = props.icosphere(level)
    random = np.random.default_rng(seed)
    bumps = 1 + roughness * props.fbm(vertices * 2.3 + random.random(3) * 10, 3)
    points = vertices * bumps[:, None] * np.array(radii)
    if squash is not None:
        points = squash(points)
    points = points + np.array(center)
    normals = props.vertex_normals(points, faces)
    mesh.add(MATERIAL, points, normals, faces)
    return points


def bone(props, mesh, start, end, radius, knob=1.5, seed=0):
    """длинная кость: стержень и утолщения на концах."""
    props.cylinder(mesh, MATERIAL, start, end, radius, sides=8, caps=False, radius_end=radius * 0.9)
    for number, point in enumerate((start, end)):
        blob(props, mesh, point, (radius * knob, radius * knob, radius * knob), seed + number, level=1, roughness=0.18)


def curve(props, mesh, points, radius, radius_end=None, sides=7):
    """изогнутая кость (ребро, рог, коготь) по ломаной, сужается к концу."""
    radius_end = radius if radius_end is None else radius_end
    count = len(points) - 1
    for index in range(count):
        r0 = radius + (radius_end - radius) * index / count
        r1 = radius + (radius_end - radius) * (index + 1) / count
        props.cylinder(mesh, MATERIAL, points[index], points[index + 1], r0, sides=sides, caps=index == count - 1,
                       radius_end=r1)


def giant(props, frame, length, seed=1):
    """гигантский демон на спине: голова на +x. Возвращает (mesh, колонны-тени [точки])."""
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    shadow_parts = []
    unit = length / 520.0
    # ----- череп: длинный, клиновидный, с надбровьем и челюстью, глазницы - тёмные провалы не
    # делаем (один материал), их заменяют выступы надбровья
    skull_x = 0.42 * length
    skull = blob(props, mesh, frame(skull_x, 0, 40 * unit), (70 * unit, 50 * unit, 40 * unit), seed + 1, level=3,
                 roughness=0.1, squash=lambda p: p * np.where(p[:, :1] > 0, 1.0, 0.85))
    shadow_parts.append(skull)
    for side in (1, -1):        # надбровья и скулы
        blob(props, mesh, frame(skull_x + 30 * unit, side * 24 * unit, 52 * unit), (20 * unit, 14 * unit, 10 * unit),
             seed + 2 + side, level=2)
        blob(props, mesh, frame(skull_x + 6 * unit, side * 40 * unit, 22 * unit), (24 * unit, 10 * unit, 12 * unit),
             seed + 4 + side, level=2)
    # морда и нижняя челюсть (приоткрыта)
    blob(props, mesh, frame(skull_x + 64 * unit, 0, 22 * unit), (36 * unit, 26 * unit, 18 * unit), seed + 6, level=2)
    jaw = [frame(skull_x - 10 * unit, side * 30 * unit, 8 * unit) for side in (1, -1)]
    for side in (1, -1):
        curve(props, mesh, [frame(skull_x - 18 * unit, side * 34 * unit, 18 * unit),
                            frame(skull_x + 20 * unit, side * 30 * unit, 6 * unit),
                            frame(skull_x + 70 * unit, side * 14 * unit, 4 * unit)], 9 * unit, 6 * unit)
    for tooth in range(7):      # клыки верхней челюсти, вниз
        for side in (1, -1):
            base = frame(skull_x + (40 + tooth * 8) * unit, side * (22 - tooth * 2) * unit, 12 * unit)
            tip = base + np.array([0, 0, -(14 - tooth) * unit])
            props.cylinder(mesh, MATERIAL, base, tip, 3.2 * unit, sides=5, caps=False, radius_end=0.4)
    # рога: большая пара назад и вверх, малая - вбок
    for side in (1, -1):
        big = [frame(skull_x - 6 * unit - step * 12 * unit, side * (32 + step * 10 - step * step * 0.9) * unit,
                     (62 + step * 22 - step * step * 1.2) * unit) for step in range(9)]
        curve(props, mesh, big, 15 * unit, 2 * unit)
        small = [frame(skull_x + 20 * unit, side * (40 + step * 12) * unit, (44 + step * 6) * unit) for step in range(4)]
        curve(props, mesh, small, 7 * unit, 1.5 * unit)
        shadow_parts.append(np.array(big))
    # ----- шея и позвоночник (лёжа - позвонки на земле, остистые отростки вбок-вниз не видны)
    spine_points = [frame(x * unit, 0, (14 + 3 * math.sin(x / 60.0)) * unit) for x in range(int(0.37 * 520), -int(0.2 * 520), -24)]
    for number, point in enumerate(spine_points):
        blob(props, mesh, point, (11 * unit, 15 * unit, 11 * unit), seed + 20 + number, level=1, roughness=0.15)
    curve(props, mesh, spine_points, 6 * unit, 6 * unit)
    # ----- рёбра: четыре пары дуг над грудью (лёжа на спине - дугами вверх) и грудина
    rib_xs = [0.0, -0.07, -0.14, -0.21, -0.28]
    sternum = []
    for number, rib_x in enumerate(rib_xs):
        x = rib_x * length
        half_width = (84 - number * 5) * unit
        top = (118 - number * 7) * unit
        center_z = (top + 16 * unit) / 2
        radius_z = (top - 16 * unit) / 2
        for side in (1, -1):
            # полуэллипс от позвоночника (низ) через самую широкую точку к грудине (верх)
            arc = []
            for step in range(13):
                angle = -math.pi / 2 + math.pi * step / 12
                lean = 10 * unit * math.sin(angle)            # верх ребра чуть к тазу
                arc.append(frame(x - lean, side * (half_width * math.cos(angle) + 8 * unit * (1 - abs(math.sin(angle)))),
                                 center_z + radius_z * math.sin(angle)))
            if number == 3 and side == -1:
                arc = arc[:8]                                 # сломанное ребро
            curve(props, mesh, arc, 10 * unit, 6.5 * unit)
            shadow_parts.append(np.array(arc))
        sternum.append(frame(x - 10 * unit, 0, top))
    curve(props, mesh, sternum, 12 * unit, 8 * unit)
    # ----- таз
    pelvis_x = -0.16 * length
    for side in (1, -1):
        blob(props, mesh, frame(pelvis_x - 14 * unit, side * 30 * unit, 22 * unit), (34 * unit, 22 * unit, 14 * unit),
             seed + 40 + side, level=2, roughness=0.14)
    pelvis = blob(props, mesh, frame(pelvis_x - 30 * unit, 0, 16 * unit), (22 * unit, 18 * unit, 12 * unit), seed + 43,
                  level=2)
    shadow_parts.append(pelvis)
    # ----- хвост: позвонки сужаются, изгибается вбок
    tail = [frame(pelvis_x - 40 * unit - step * 22 * unit, 40 * math.sin(step / 3.5) * unit, 10 * unit) for step in range(12)]
    for number, point in enumerate(tail):
        size = (9 - number * 0.55) * unit
        blob(props, mesh, point, (size * 1.2, size, size), seed + 60 + number, level=1)
    curve(props, mesh, tail, 4.5 * unit, 1.2 * unit)
    # ----- руки: раскинуты в стороны, плечо, предплечье (две кости), кисть с когтями
    for side in (1, -1):
        shoulder = frame(0.02 * length, side * 64 * unit, 22 * unit)
        elbow = frame(0.16 * length, side * 170 * unit, 12 * unit)
        wrist = frame(0.05 * length, side * 260 * unit, 10 * unit)
        bone(props, mesh, shoulder, elbow, 12 * unit, seed=seed + 80 + side)
        bone(props, mesh, elbow, wrist + np.array([0, 0, 2 * unit]), 8 * unit, seed=seed + 82 + side)
        bone(props, mesh, elbow + frame.left * side * 6 * unit, wrist - frame.left * side * 6 * unit, 6 * unit,
             seed=seed + 84 + side)
        for finger in range(4):
            angle = math.radians(-60 + finger * 40)
            base = wrist
            direction = frame.forward * math.cos(angle) + frame.left * side * math.sin(angle)
            knuckle = base + direction * 36 * unit
            tip = knuckle + direction * 30 * unit + np.array([0, 0, 10 * unit])
            claw = tip + direction * 16 * unit + np.array([0, 0, -12 * unit])
            curve(props, mesh, [base, knuckle, tip, claw], 4 * unit, 1.0)
    # ----- ноги: согнуты, бедро, голень, стопа с тремя когтями
    for side in (1, -1):
        hip = frame(pelvis_x - 20 * unit, side * 44 * unit, 20 * unit)
        knee = frame(pelvis_x - 140 * unit, side * 120 * unit, 40 * unit)
        ankle = frame(pelvis_x - 250 * unit, side * 96 * unit, 10 * unit)
        bone(props, mesh, hip, knee, 14 * unit, seed=seed + 90 + side)
        bone(props, mesh, knee, ankle, 10 * unit, seed=seed + 92 + side)
        for toe in range(3):
            angle = math.radians(-30 + toe * 30)
            direction = -frame.forward * math.cos(angle) + frame.left * side * math.sin(angle)
            middle = ankle + direction * 34 * unit
            claw = middle + direction * 26 * unit + np.array([0, 0, -6 * unit])
            curve(props, mesh, [ankle, middle, claw], 5 * unit, 1.0)
    return mesh, shadow_parts


def small(props, frame, length, kind, seed):
    """мелкий скелет: 'imp' - двуногий с рожками, 'beast' - четвероногий с длинной мордой."""
    mesh = props.Mesh()
    unit = length / 60.0
    random = np.random.default_rng(seed)
    if kind == 'imp':
        blob(props, mesh, frame(26 * unit, 0, 5 * unit), (6 * unit, 5 * unit, 4.5 * unit), seed, level=2)
        for side in (1, -1):
            curve(props, mesh, [frame(26 * unit, side * 3 * unit, 8 * unit), frame(24 * unit, side * 6 * unit, 12 * unit),
                                frame(21 * unit, side * 7 * unit, 14 * unit)], 1.2 * unit, 0.3)
        spine = [frame(x * unit, random.uniform(-1, 1) * unit, 3 * unit) for x in range(20, -8, -4)]
        curve(props, mesh, spine, 1.6 * unit, 1.2 * unit)
        for number, rib_x in enumerate((15, 12, 9, 6)):
            for side in (1, -1):
                curve(props, mesh, [frame(rib_x * unit, side * 1 * unit, 3 * unit), frame(rib_x * unit, side * 6 * unit, 6 * unit),
                                    frame(rib_x * unit, side * 4 * unit, 10 * unit)], 0.9 * unit, 0.6 * unit)
        for side in (1, -1):
            bone(props, mesh, frame(16 * unit, side * 6 * unit, 3 * unit),
                 frame((6 + random.uniform(-4, 4)) * unit, side * 16 * unit, 2 * unit), 1.3 * unit, seed=seed + side)
            bone(props, mesh, frame(-6 * unit, side * 4 * unit, 3 * unit),
                 frame((-26 + random.uniform(-3, 3)) * unit, side * 8 * unit, 2 * unit), 1.6 * unit, seed=seed + 5 + side)
    else:
        blob(props, mesh, frame(30 * unit, 0, 6 * unit), (12 * unit, 5 * unit, 5 * unit), seed, level=2)
        spine = [frame(x * unit, 0, 6 * unit) for x in range(22, -26, -4)]
        curve(props, mesh, spine, 2.0 * unit, 1.0 * unit)
        for rib_x in (16, 12, 8, 4, 0):
            for side in (1, -1):
                curve(props, mesh, [frame(rib_x * unit, side * 1 * unit, 6 * unit), frame(rib_x * unit, side * 7 * unit, 4 * unit),
                                    frame(rib_x * unit, side * 6 * unit, 0.5 * unit)], 1.0 * unit, 0.7 * unit)
        for leg_x in (14, -12):
            for side in (1, -1):
                bone(props, mesh, frame(leg_x * unit, side * 4 * unit, 5 * unit),
                     frame((leg_x + random.uniform(-6, 6)) * unit, side * 18 * unit, 1.5 * unit), 1.4 * unit,
                     seed=seed + 40 + leg_x + side)
    return mesh


SMALL = [  # x, y, угол, длина, вид
    (-760, 980, 30, 60, 'imp'), (300, 1180, 160, 70, 'beast'), (1100, 640, 250, 58, 'imp'), (-1450, 650, 100, 66, 'beast'),
    (-420, 260, 200, 56, 'imp'), (420, -160, 80, 62, 'beast'), (-700, -1000, 300, 60, 'imp'), (240, -1180, 20, 70, 'beast'),
    (1150, -600, 120, 58, 'imp'), (-1460, -620, 260, 66, 'beast'), (-140, -470, 340, 56, 'imp'), (760, 1050, 60, 54, 'imp'),
]


def place_all(isl, props, lay, models=True):
    """models=False - только коллизия (копия карты для навигации ботов)"""
    data = lay.SKELETON
    ox, oy = data['origin']
    length = data['length']
    ground = isl.ground_min(ox - length * 0.6, oy - length * 0.4, ox + length * 0.6, oy + length * 0.4) - 2
    # модель смотрит головой на запад (-x): угол 180
    frame = Frame((ox, oy), 180 + data['angle'], ground)
    if models:
        props._caster_pause[0] = True
        mesh, shadow_parts = giant(props, frame, length)
        props._caster_pause[0] = False
        # модель больше 1000 единиц по размаху не бывает (MD3 до +-511 от центра)
        props.add_prop('demon_skeleton', mesh)
        for part in shadow_parts:
            props.caster(np.asarray(part), props.CASTER_FULL)
    # коллизия: череп, грудная клетка, таз (как inferno_balance.skeleton_parts)
    def ring(cx, cy, radius, sides=10):
        return [(cx + radius * math.cos(2 * math.pi * k / sides), cy + radius * math.sin(2 * math.pi * k / sides))
                for k in range(sides)]
    isl.add_prism(ring(ox - length * 0.42, oy, length * 0.1), ground - 10, ground + 70, 'clip_solid', 'clip_solid',
                  'clip_solid')
    ribs = [(ox - length * 0.30, oy - length * 0.14), (ox + length * 0.02, oy - length * 0.16),
            (ox + length * 0.02, oy + length * 0.16), (ox - length * 0.30, oy + length * 0.14)]
    isl.add_prism(ribs, ground - 10, ground + 100, 'clip_solid', 'clip_solid', 'clip_solid')
    isl.add_prism(ring(ox + length * 0.16, oy, length * 0.075), ground - 10, ground + 34, 'clip_solid', 'clip_solid',
                  'clip_solid')
    for number, (x, y, angle, size, kind) in enumerate(SMALL if models else []):
        base = isl.ground_min(x - size / 2, y - size / 2, x + size / 2, y + size / 2) - 1
        props._caster_pause[0] = True
        small_mesh = small(props, Frame((x, y), angle, base), size, kind, 300 + number)
        props._caster_pause[0] = False
        props.add_prop(f'skeleton_{number}', small_mesh)
