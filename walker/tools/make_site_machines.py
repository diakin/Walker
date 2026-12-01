"""Строительная техника карты «Стройка» (wk_site), подробные модели (01.12.2026).

python3 walker/tools/make_site_machines.py <папка данных>

Пишет <папка>/models/sitemachines/mixer.glb и excavator.glb (единицы Quake, x вперёд, y влево,
z вверх, начало - на земле под серединой машины) и пустой scripts/walker_site_machines.shader.
Затем их запекает bake_weapons.py (износ, грязь снизу, тени в углах, надписи, блеск):

    WALKER_BAKE_DIR=models/sitemachines WALKER_BAKE_SHADER=scripts/walker_site_machines.shader \\
    WALKER_BAKE_SCALE=6 WALKER_BAKE_RESOLUTION=2048 WALKER_BAKE_SUPERSAMPLE=1 \\
    python3 walker/tools/bake_weapons.py <папка данных>

На карте это сущности misc_walker_model (g_misc.c): их рисует игра как модели роботов и оружия -
с бликом, рельефом и отражением окружения; стёкла кабин прозрачные (класс glass в
bake_weapons.py), за ними видны сиденья, приборная панель, руль, рычаги.

Размер (01.12.2026): роботы ростом 65-75 единиц - около 15 м при 4,5 единицы на метр, а машины
были построены в 6-7 раз крупнее настоящих. Геометрия и запекание остались в прежних единицах
(износ, грязь, надписи подобраны под них), а игра уменьшает модель при загрузке:
asset.extras.q3_scale = RENDER_SCALE машины. Бетономешалка 0,155 - 42 × 12 × 18 единиц
(9,4 × 2,7 × 3,9 м), экскаватор 0,14 - гусеницы 21 единица (4,7 м), кабина 14 (3,1 м).
Столкновения и тени на карте (make_map_site.py) берут те же множители.

Геометрия - помощники make_robots.py (box, cylinder, lathe, outline_plate, hose, decal).
"""
import math, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_robots as mr

OUT = sys.argv[1]
FOLDER = 'models/sitemachines'
# во сколько раз игра уменьшает модель (asset.extras.q3_scale), см. начало файла
RENDER_SCALE = {'mixer': 0.155, 'excavator': 0.14}


# ================================================================ помощники

def box(part, material, x0, y0, z0, x1, y1, z1, bevel=0.0):
    center = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    size = (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0))
    mr.box(part, material, center, size, min(bevel, min(size) * 0.45))


def cyl(part, material, start, end, radius, sides=16, radius_end=None, caps=True):
    mr.cylinder(part, material, start, end, radius, sides, radius_end, caps)


def obox(part, material, center, along, across, half, bevel=0.0):
    """брус, повёрнутый по направлению along (в плоскости с across); half - половины размеров
    по along, across и по третьей оси"""
    center = np.asarray(center, dtype=float)
    along = np.asarray(along, dtype=float); along /= np.linalg.norm(along)
    across = np.asarray(across, dtype=float)
    across = across - along * (across @ along); across /= np.linalg.norm(across)
    third = np.cross(along, across)
    points = []
    for sa in (-1, 1):
        for sb in (-1, 1):
            for sc in (-1, 1):
                corner = center + along * sa * half[0] + across * sb * half[1] + third * sc * half[2]
                if bevel <= 0:
                    points.append(corner)
                    continue
                points.append(corner - along * sa * bevel)
                points.append(corner - across * sb * bevel)
                points.append(corner - third * sc * bevel)
    mr.hull(part, material, [tuple(point) for point in points])


def beam(part, material, start, end, width, height=None, up=(0, 0, 1)):
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    direction = end - start
    length = np.linalg.norm(direction)
    up = np.asarray(up, dtype=float)
    if abs(direction @ up) / length > 0.95:
        up = np.array([1.0, 0, 0])
    across = np.cross(up, direction)
    obox(part, material, (start + end) / 2, direction, across, (length / 2, width / 2, (height or width) / 2))


def plate_xz(part, material, outline, y0, y1, bevel=0.3):
    """плита по контуру в плоскости XZ (против часовой, если смотреть с +Y)"""
    points = [np.array([x, z], dtype=float) for x, z in outline]
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
    if area < 0:
        points = points[::-1]
    mr.outline_plate(part, material, points, min(y0, y1), max(y0, y1), bevel)


def pane(part, material, corners, thickness=0.35):
    """стекло: четырёхугольник corners, толщина в обе стороны"""
    corners = [np.asarray(corner, dtype=float) for corner in corners]
    normal = np.cross(corners[1] - corners[0], corners[3] - corners[0])
    normal /= np.linalg.norm(normal)
    points = [corner + normal * sign * thickness / 2 for corner in corners for sign in (-1, 1)]
    mr.hull(part, material, [tuple(point) for point in points])


def bezier(points, steps):
    """квадратичная или кубическая кривая Безье по опорным точкам (2D)"""
    points = [np.asarray(point, dtype=float) for point in points]
    result = []
    for index in range(steps + 1):
        fraction = index / steps
        layer = points
        while len(layer) > 1:
            layer = [a * (1 - fraction) + b * fraction for a, b in zip(layer, layer[1:])]
        result.append(layer[0])
    return result


def ribbon_outline(centre, half_widths):
    """контур полосы вдоль ломаной centre (2D) с полушириной half_widths в каждой точке"""
    left, right = [], []
    for index, point in enumerate(centre):
        before = centre[max(index - 1, 0)]
        after = centre[min(index + 1, len(centre) - 1)]
        tangent = after - before
        tangent /= np.linalg.norm(tangent)
        normal = np.array([-tangent[1], tangent[0]])
        left.append(point + normal * half_widths[index])
        right.append(point - normal * half_widths[index])
    return [tuple(point) for point in left + right[::-1]]


def wheel(part, center, outward, radius, width, rim='paint_white', dual=False, sides=24):
    """колесо грузовика: шина с закруглёнными плечами и тремя продольными канавками,
    диск-тарелка со ступицей и восемью гайками (у внутреннего спаренного гаек не видно). outward - +1 колесо слева (смотрит в +Y)."""
    center = np.asarray(center, dtype=float)
    axis = np.array([0.0, float(outward), 0.0])
    half = width / 2
    start = center - axis * half
    groove = radius - 0.55
    tread = [(0.0, radius * 0.62), (0.0, radius * 0.86), (width * 0.08, radius - 0.6), (width * 0.18, radius),
             (width * 0.33, radius), (width * 0.35, groove), (width * 0.39, groove), (width * 0.41, radius),
             (width * 0.59, radius), (width * 0.61, groove), (width * 0.65, groove), (width * 0.67, radius),
             (width * 0.82, radius), (width * 0.92, radius - 0.6), (width, radius * 0.86), (width, radius * 0.62)]
    mr.lathe(part, 'rubber', start, axis, tread, sides, smooth=False)
    face = center + axis * half
    dish = 0.0 if dual else -0.9
    mr.lathe(part, rim, face, axis, [(0.0, radius * 0.62), (dish * 0.3, radius * 0.6), (dish, radius * 0.5),
                                     (dish, radius * 0.24), (dish + 0.5, radius * 0.2), (dish + 0.5, 0.0)], sides, smooth=False)
    mr.lathe(part, 'steel_bare', face + axis * (dish + 0.5), axis, [(0.0, radius * 0.17), (1.2, radius * 0.15),
                                                                     (1.6, radius * 0.08), (1.7, 0.0)], 14, smooth=False)
    helper = np.array([1.0, 0, 0]); third = np.array([0, 0, 1.0])
    for index in range(0 if dual else 8):
        angle = 2 * math.pi * index / 8
        offset = (helper * math.cos(angle) + third * math.sin(angle)) * radius * 0.34
        mr.bolt(part, face + axis * (dish + 0.45) + offset, axis, 0.42, 0.55, 'steel_bare')
    # закрыть внутреннюю сторону шины
    mr.lathe(part, 'rubber', start, -axis, [(0.0, radius * 0.62), (0.0, 0.0)], sides, smooth=False)


def lamp(part, center, facing, half_y, half_z, lens='headlight', depth=1.2):
    """фара или фонарь: корпус-рамка и стекло, обращённое в сторону facing (+X или -X)"""
    x, y, z = center
    sign = 1 if facing > 0 else -1
    box(part, 'chassis', x - sign * depth, y - half_y - 0.5, z - half_z - 0.5, x, y + half_y + 0.5, z + half_z + 0.5, 0.3)
    box(part, lens, x, y - half_y, z - half_z, x + sign * 0.5, y + half_y, z + half_z, 0.2)


def handrail(part, points, material='machine_yellow', radius=0.7, posts=()):
    points = [np.asarray(point, dtype=float) for point in points]
    for first, second in zip(points, points[1:]):
        cyl(part, material, first, second, radius, 10, caps=False)
    for point in points:
        mr.lathe(part, material, point - np.array([0, 0, radius]), (0, 0, 1),
                 [(0, 0.0), (radius * 0.4, radius * 0.9), (radius, radius), (radius * 1.6, radius * 0.9), (radius * 2, 0.0)], 10)
    for index, base_z in posts:
        top = points[index]
        cyl(part, material, (top[0], top[1], base_z), top, radius, 10, caps=False)


def write(name, part, decals, ground_dirt):
    root = mr.Node(name, (0, 0, 0), part)
    folder = os.path.join(OUT, FOLDER)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f'{name}.glb')
    mr.write_glb(path, root, [], 1.0, FOLDER)
    mr.add_glb_decals(path, decals)
    # признаки для запекания: дула нет, грязь снизу до ground_dirt единиц
    data = open(path, 'rb').read()
    import json, struct
    length = struct.unpack('<I', data[12:16])[0]
    document = json.loads(data[20:20 + length])
    binary = data[20 + length + 8:]
    document['asset'].setdefault('extras', {}).update({'walker_no_muzzle': True, 'walker_ground_dirt': ground_dirt,
                                                       'q3_scale': RENDER_SCALE[name]})
    text = json.dumps(document, separators=(',', ':')).encode()
    text += b' ' * ((4 - len(text) % 4) % 4)
    with open(path, 'wb') as handle:
        handle.write(struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(text) + 8 + len(binary)))
        handle.write(struct.pack('<II', len(text), 0x4E4F534A)); handle.write(text)
        handle.write(struct.pack('<II', len(binary), 0x004E4942)); handle.write(binary)
    print(f'{name}: {part.triangles()} triangles, materials {sorted(part.groups)}')


def text_decal(part, center, normal, up, width, height, lines, color, background=None):
    extra = {'lines': lines, 'color': color, 'depth': 1.5}
    if background:
        extra['background'] = background
    mr.decal(part, 'text', center, normal, up, width, height, **extra)


# ================================================================ бетономешалка

def mixer():
    """автобетоносмеситель с кабиной над двигателем: рама из двух лонжеронов, три моста
    (передний и задняя тележка со спаренными колёсами), кабина с лобовым, боковыми и задним
    окнами, дверями, ручками, ступенями, зеркалами, козырьком, обтекателем и маячком, решётка
    радиатора, бампер с фарами и поворотниками, дворники; внутри - приборная панель, руль,
    два сиденья. За кабиной водяной бак и выхлопная труба; барабан с поясами краски, опорным
    кольцом на роликах, передней опорой с редуктором и задней стойкой; загрузочная воронка,
    разгрузочный лоток, лестница с площадкой и поручнем; топливный бак, ресиверы, ящик
    аккумуляторов, боковые защитные брусья, крылья, брызговики, задние фонари, номер."""
    part = mr.Part()
    decals = []
    radius = 17.0
    wheel_z = radius
    # рама
    for y in (-20, 20):
        box(part, 'chassis', -134, y - 2.5, 26, 116, y + 2.5, 36, 0.4)
        box(part, 'chassis', -134, y - 2.5, 26, 116, y - 1.5 if y > 0 else y + 1.5, 36, 0.2)
    for x in (-128, -100, -68, -30, 10, 50, 100):
        box(part, 'chassis', x - 2, -18, 28, x + 2, 18, 34, 0.3)
    # колёса и мосты
    for x, dual in ((92, False), (-52, True), (-86, True)):
        cyl(part, 'chassis', (x, -30, wheel_z), (x, 30, wheel_z), 3.5, 14)
        box(part, 'chassis', x - 7, -12, wheel_z - 5, x + 7, 12, wheel_z + 5, 1.5)        # картер моста
        for side in (-1, 1):
            if dual:
                wheel(part, (x, side * 26, wheel_z), side, radius, 9.5, 'steel_bare', True)
                wheel(part, (x, side * 35.8, wheel_z), side, radius, 9.5, 'paint_white')
            else:
                wheel(part, (x, side * 32.5, wheel_z), side, radius, 10.5, 'paint_white')
            # рессора
            box(part, 'steel_bare', x - 16, side * 20 - 2.5, wheel_z + 4, x + 16, side * 20 + 2.5, wheel_z + 7, 0.5)
    # крылья передних колёс: дуга над колесом
    for side in (-1, 1):
        arc_outer = [(92 + 20.5 * math.cos(math.radians(a)), wheel_z + 20.5 * math.sin(math.radians(a))) for a in range(5, 176, 10)]
        arc_inner = [(92 + 19.0 * math.cos(math.radians(a)), wheel_z + 19.0 * math.sin(math.radians(a))) for a in range(175, 4, -10)]
        plate_xz(part, 'chassis', arc_outer + arc_inner, side * 26.5, side * 39.5, 0.3)
    # задние крылья тележки и брызговики
    for side in (-1, 1):
        box(part, 'chassis', -108, side * 21, 37, -30, side * 41, 39, 0.4)
        box(part, 'chassis', -108, side * 39.5, 33, -30, side * 41, 39, 0.3)
        box(part, 'rubber', -111, side * 22, 9, -109, side * 40, 37, 0.3)
        box(part, 'rubber', -27, side * 22, 14, -25, side * 40, 37, 0.3)
    # боковые защитные брусья между мостами
    for side in (-1, 1):
        for z in (20, 28):
            box(part, 'paint_white', -24, side * 38, z - 1.5, 70, side * 39.5, z + 1.5, 0.4)
        for x in (-20, 24, 66):
            box(part, 'chassis', x - 1, side * 22, 18, x + 1, side * 38.5, 30, 0.2)

    # ---------------- кабина
    cab_x0, cab_x1 = 74, 126
    floor, belt, roof = 36, 64, 95
    box(part, 'machine_orange', cab_x0, -37, floor, cab_x1, 37, belt, 2.5)
    # верх кабины: стойки, крыша, задняя стенка, рамки окон
    front_top = cab_x1 - 4.5
    for side in (-1, 1):
        beam(part, 'machine_orange', (cab_x1 - 1.5, side * 35.5, belt - 1), (front_top, side * 34.8, roof - 1), 3.2, 3.2)
        beam(part, 'machine_orange', (97, side * 36, belt - 1), (97, side * 36, roof - 1), 3.0, 2.4)
        beam(part, 'machine_orange', (cab_x0 + 1.5, side * 35.5, belt - 1), (cab_x0 + 1.5, side * 35.5, roof - 1), 3.0, 3.0)
    box(part, 'machine_orange', cab_x0 - 0.5, -37, roof - 2.5, front_top + 1, 37, roof + 1.5, 1.6)
    box(part, 'machine_orange', cab_x0, -36, belt - 1, cab_x0 + 2.5, 36, roof - 1, 0.6)
    box(part, 'glass_cab', cab_x0 - 0.3, -16, belt + 6, cab_x0 + 0.3, 16, roof - 8)        # заднее окно
    # обтекатель на крыше и козырёк
    mr.hull(part, 'machine_orange', [(82, -33, roof + 1.5), (82, 33, roof + 1.5), (118, -33, roof + 1.5), (118, 33, roof + 1.5),
                                     (86, -28, roof + 13), (86, 28, roof + 13), (98, -28, roof + 13), (98, 28, roof + 13)])
    box(part, 'machine_orange', front_top - 1, -35, roof - 3.5, front_top + 4.5, 35, roof - 1.5, 0.6)
    mr.lathe(part, 'lamp_amber', (92, 0, roof + 13), (0, 0, 1), [(0, 2.6), (2.5, 2.4), (3.5, 1.6), (3.9, 0.0)], 16)
    box(part, 'chassis', 89, -3, roof + 12.5, 95, 3, roof + 13.2, 0.2)
    # стёкла: лобовое, дверные, задние боковые
    pane(part, 'glass_cab', [(cab_x1 - 1.6, -33.8, belt + 0.5), (cab_x1 - 1.6, 33.8, belt + 0.5),
                             (front_top - 0.2, 33.2, roof - 2.2), (front_top - 0.2, -33.2, roof - 2.2)])
    for side in (-1, 1):
        y = side * 36.6
        pane(part, 'glass_cab', [(99, y, belt + 1), (cab_x1 - 3.4, y, belt + 1), (front_top - 1.6, y, roof - 2.5), (99, y, roof - 2.5)])
        pane(part, 'glass_cab', [(cab_x0 + 3.2, y, belt + 1), (95.4, y, belt + 1), (95.4, y, roof - 2.5), (cab_x0 + 3.2, y, roof - 2.5)])
        # дверь: накладка, щель, ручка, ступени, поручень
        box(part, 'machine_orange', 98.5, side * 37.0 - 0.4 * side, floor + 1, cab_x1 - 2, side * 37.4, belt - 1, 0.4)
        box(part, 'chassis', 97.6, side * 37.0, floor + 1, 98.4, side * 37.5, belt + 0.5, 0.1)
        box(part, 'chrome', 101, side * 37.4, belt - 6, 106, side * 38.4, belt - 4.6, 0.3)
        for step_z in (12, 24):
            box(part, 'grille', 100, side * 34, step_z - 1, 120, side * 40, step_z + 1, 0.3)
            box(part, 'chassis', 100, side * 39.5, step_z - 4, 101.5, side * 40.5, step_z + 1, 0.2)
            box(part, 'chassis', 118.5, side * 39.5, step_z - 4, 120, side * 40.5, step_z + 1, 0.2)
        cyl(part, 'chrome', (cab_x1 - 3, side * 38.3, floor + 4), (cab_x1 - 3, side * 38.3, belt + 10), 0.7, 10)
        # зеркало на кронштейне
        beam(part, 'chassis', (cab_x1 - 2, side * 37, belt + 18), (cab_x1 - 6, side * 46, belt + 21), 1.4)
        beam(part, 'chassis', (cab_x1 - 2, side * 37, belt + 6), (cab_x1 - 6, side * 46, belt + 9), 1.2)
        box(part, 'chassis', cab_x1 - 9, side * 44 - 2, belt + 4, cab_x1 - 4, side * 44 + 2, belt + 24, 0.8)
        box(part, 'chrome', cab_x1 - 9.4, side * 44 - 1.6, belt + 5, cab_x1 - 8.9, side * 44 + 1.6, belt + 23, 0.2)
        # поворотник на углу кабины
        box(part, 'lamp_amber', cab_x1 - 6, side * 37, belt - 8, cab_x1 - 1, side * 37.8, belt - 5, 0.3)
        text_decal(part, (110, side * 37.5, belt - 14), (0, side, 0), (0, 0, 1), 20, 5, ['MIX-9'], (238, 236, 228))
    # внутри: пол, приборная панель, руль, сиденья, задняя стенка, потолок
    box(part, 'interior', cab_x0 + 2.5, -35, belt - 2, cab_x1 - 2.5, 35, belt - 1)
    box(part, 'interior', cab_x1 - 12, -34, belt - 2, cab_x1 - 3, 34, belt + 7, 1.5)
    box(part, 'grille', cab_x1 - 11, 12, belt + 6.5, cab_x1 - 5, 26, belt + 7.6, 0.3)        # приборы
    steering = np.array([cab_x1 - 13, 19, belt + 11])
    mr.torus(part, 'seat', steering, (0.7, 0, 0.7), 5.0, 0.7, 20, 8)
    cyl(part, 'seat', steering, steering + np.array([5, 0, -5]), 0.8, 8)
    for y in (19, -15):
        box(part, 'seat', 84, y - 7, belt - 1, 96, y + 7, belt + 5, 1.5)
        box(part, 'seat', 82, y - 7, belt + 4, 86, y + 7, belt + 22, 1.5)
        box(part, 'seat', 82.5, y - 4, belt + 22, 85.5, y + 4, belt + 27, 1.0)
    box(part, 'interior', cab_x0 + 2.5, -35, roof - 3.5, front_top - 1, 35, roof - 2.5)
    # дворники
    for y in (-14, 12):
        beam(part, 'chassis', (cab_x1 - 1.0, y, belt + 1.5), (cab_x1 - 2.4, y + 14, belt + 9), 0.8, 0.5)
    # перед: решётка, эмблема без марки, бампер, фары, туманки, номер
    box(part, 'grille', cab_x1 - 0.5, -22, 42, cab_x1 + 0.8, 22, 58, 0.4)
    for z in range(43, 58, 3):
        box(part, 'chrome', cab_x1 + 0.6, -21, z, cab_x1 + 1.3, 21, z + 1.0, 0.2)
    box(part, 'chrome', cab_x1 + 0.4, -6, 58.5, cab_x1 + 1.4, 6, 61, 0.4)
    box(part, 'chassis', cab_x1 - 4, -39, 22, cab_x1 + 4.5, 39, 34, 1.5)
    box(part, 'grille', cab_x1 + 4.3, -30, 24, cab_x1 + 4.7, 30, 27, 0.2)
    for side in (-1, 1):
        lamp(part, (cab_x1 + 1.0, side * 28.5, 46.5), 1, 5.5, 3.2)
        lamp(part, (cab_x1 + 1.0, side * 28.5, 40.0), 1, 3.0, 1.4, 'lamp_amber')
        lamp(part, (cab_x1 + 4.6, side * 33, 30.0), 1, 2.4, 1.5)
    box(part, 'paint_white', cab_x1 + 4.5, -10, 28.5, cab_x1 + 5.0, 10, 33.5, 0.2)
    text_decal(part, (cab_x1 + 5.1, 0, 31), (1, 0, 0), (0, 0, 1), 19, 4.6, ['A 260 BC'], (20, 20, 20))

    # ---------------- за кабиной: водяной бак, выхлоп, топливо, ресиверы, аккумуляторы
    cyl(part, 'paint_white', (68, -28, 50), (68, 28, 50), 8, 24)
    for y in (-18, 0, 18):
        mr.tube_ring(part, 'chassis', (68, y - 0.8, 50), (0, 1, 0), 1.6, 8.5, 7.9, 24)
    cyl(part, 'chrome', (68, 28, 44), (68, 31, 44), 1.2, 10)
    box(part, 'chassis', 60, -24, 36, 76, -18, 42, 0.5)
    box(part, 'chassis', 60, 18, 36, 76, 24, 42, 0.5)
    cyl(part, 'chassis', (72, -31, 36), (72, -31, 108), 2.3, 14)
    cyl(part, 'chrome', (72, -31, 108), (72, -31, 112), 2.3, 14, 2.0)
    box(part, 'chassis', 69.5, -34.5, 70, 74.5, -33, 96, 0.4)                              # кожух трубы
    box(part, 'steel_bare', 30, -38.5, 22, 58, -24, 36, 2.5)                               # топливный бак
    for x in (34, 54):
        box(part, 'chassis', x - 1, -39, 21.5, x + 1, -23.5, 36.5, 0.2)
    cyl(part, 'chrome', (44, -38.5, 36), (44, -38.5, 38), 2.2, 12)
    for z in (24, 31):
        cyl(part, 'chassis', (2, 27, z), (24, 27, z), 3.4, 14)
    box(part, 'chassis', 30, 24, 22, 54, 37, 35, 1.0)                                       # ящик аккумуляторов
    box(part, 'grille', 31, 36.6, 23, 53, 37.4, 34, 0.3)

    # ---------------- барабан
    front = np.array([58.0, 0.0, 60.0])
    rear = np.array([-118.0, 0.0, 92.0])
    axis = (rear - front) / np.linalg.norm(rear - front)
    length = np.linalg.norm(rear - front)
    profile = [(0.0, 9.0), (4.0, 16.0), (16.0, 25.0), (34.0, 31.0), (58.0, 33.5), (88.0, 33.0), (112.0, 29.0),
               (136.0, 22.0), (156.0, 16.0), (length - 6, 12.5), (length, 12.0)]
    bands = [('machine_orange', 0, 3), ('paint_white', 2, 4), ('machine_orange', 3, 6), ('paint_white', 5, 7), ('machine_orange', 6, 10)]

    def drum_radius(distance):
        distances = [point[0] for point in profile]
        return float(np.interp(distance, distances, [point[1] for point in profile]))

    # пояса краски: профиль режется по отметкам
    marks = [0.0, 16.0, 40.0, 58.0, 82.0, 104.0, 128.0, length]
    materials = ['machine_orange', 'paint_white', 'machine_orange', 'paint_white', 'machine_orange', 'paint_white', 'machine_orange']
    for start, end, material in zip(marks, marks[1:], materials):
        distances = [start] + [point[0] for point in profile if start < point[0] < end] + [end]
        segment = [(distance - start, drum_radius(distance)) for distance in distances]
        mr.lathe(part, material, front + axis * start, axis, segment, 36, smooth=True)
    mr.lathe(part, 'chassis', front, -axis, [(0.0, 9.0), (2.0, 8.0), (2.5, 0.0)], 24)
    # горловина: кольцо и тёмное нутро
    mouth = front + axis * length
    mr.tube_ring(part, 'steel_bare', mouth - axis * 1.5, axis, 2.0, 13.2, 10.0, 32)
    mr.lathe(part, 'drum_inside', mouth, -axis, [(0.0, 10.0), (14.0, 8.0), (16.0, 0.0)], 24, smooth=True, inward=True)
    # опорное кольцо и ролики задней стойки
    ring_at = front + axis * 120
    mr.tube_ring(part, 'steel_bare', ring_at - axis * 2.5, axis, 5.0, drum_radius(120) + 2.2, drum_radius(120) - 0.5, 36)
    for side in (-1, 1):
        roller = ring_at + np.array([0, side * 15, -drum_radius(120) - 1.0])
        cyl(part, 'steel_bare', roller - axis * 3, roller + axis * 3, 4.0, 14)
        beam(part, 'chassis', (ring_at[0], side * 18, 36), roller, 3.2)
        beam(part, 'chassis', (ring_at[0] - 14, side * 18, 36), roller, 2.6)
    box(part, 'chassis', ring_at[0] - 18, -20, 36, ring_at[0] + 4, 20, 40, 0.5)
    # передняя опора с редуктором
    gear = front - axis * 3
    cyl(part, 'chassis', gear - axis * 6, gear + axis * 1, 7.5, 18)
    cyl(part, 'steel_bare', gear - axis * 9, gear - axis * 6, 4.0, 14)
    for side in (-1, 1):
        beam(part, 'chassis', (48, side * 20, 36), gear + np.array([0, side * 4, -4]), 3.6)
        beam(part, 'chassis', (64, side * 20, 36), gear + np.array([0, side * 4, -4]), 3.0)
    # воронка и лоток
    hopper = np.array([-126.0, 0.0, 100.0])
    mr.lathe(part, 'machine_orange', hopper, (0, 0, 1), [(0.0, 9.0), (4.0, 11.0), (14.0, 19.0), (15.0, 19.5)], 28, smooth=False)
    mr.lathe(part, 'drum_inside', hopper + np.array([0, 0, 15.0]), (0, 0, -1), [(0.0, 18.8), (11.0, 10.2), (15.0, 8.4)], 28,
             smooth=True, inward=True)
    for side in (-1, 1):
        beam(part, 'chassis', (-132, side * 18, 36), hopper + np.array([-6, side * 14, 6]), 2.6)
    chute_top = np.array([-124.0, 0.0, 84.0])
    chute_end = np.array([-150.0, 0.0, 64.0])
    direction = chute_end - chute_top
    across = np.array([0, 1.0, 0])
    lift = np.cross(direction / np.linalg.norm(direction), across)
    centre = (chute_top + chute_end) / 2
    half_length = np.linalg.norm(direction) / 2
    obox(part, 'steel_bare', centre, direction, across, (half_length, 7.0, 0.5))
    for side in (-1, 1):
        obox(part, 'steel_bare', centre + across * side * 7 - lift * 2.5, direction, across, (half_length, 0.5, 3.0))
    beam(part, 'chassis', (-132, 0, 40), centre - lift * 3, 2.4)
    # лестница слева сзади, площадка, поручень
    for y in (25, 35):
        beam(part, 'steel_bare', (-134, y, 6), (-130, y, 102), 1.4)
    for z in range(12, 100, 9):
        x = -134 + (z - 6) / 96 * 4
        cyl(part, 'steel_bare', (x, 25, z), (x, 35, z), 0.6, 8)
    box(part, 'grille', -138, 14, 100, -114, 38, 101.5, 0.3)
    handrail(part, [(-138, 38, 112), (-114, 38, 112), (-114, 14, 112)], 'paint_white', 0.7, ((0, 101.5), (1, 101.5), (2, 101.5)))
    # сзади: брус, фонари, отражатели, номер
    box(part, 'chassis', -140, -36, 16, -136, 36, 22, 0.8)
    for y in (-30, -22, 22, 30):
        cyl(part, 'chassis', (-137, y, 22), (-137, y, 28), 1.0, 8)
    for side in (-1, 1):
        lamp(part, (-136.5, side * 26, 33), -1, 5.5, 2.2, 'tail_red')
        lamp(part, (-136.5, side * 34, 33), -1, 2.2, 2.2, 'lamp_amber')
        box(part, 'tail_red', -141, side * 33 - 2, 18, -140.5, side * 33 + 2, 20.5, 0.2)
    box(part, 'paint_white', -137, -8, 24, -136.5, 8, 28.5, 0.2)
    text_decal(part, (-137.1, 0, 26.2), (-1, 0, 0), (0, 0, 1), 15.5, 4.2, ['A 260 BC'], (20, 20, 20))
    # габаритные огни вдоль рамы
    for side in (-1, 1):
        for x in (-110, -60, 0, 50):
            box(part, 'lamp_amber', x - 1.5, side * 41, 31, x + 1.5, side * 41.6, 33, 0.2)
    return part, decals


# ================================================================ экскаватор

def track_path(length_half, radius, bottom):
    """точки и касательные контура гусеницы (стадион в плоскости XZ): нижняя прямая, задняя
    дуга, верхняя прямая, передняя дуга; шаг по длине - около 7 единиц"""
    centre_z = bottom + radius
    straight = 2 * length_half
    perimeter = 2 * straight + 2 * math.pi * radius
    count = int(perimeter / 7.2)
    result = []
    for index in range(count):
        distance = perimeter * index / count
        if distance < straight:                                  # низ, вперёд
            point = (-length_half + distance, bottom); tangent = (1, 0); normal = (0, -1)
        elif distance < straight + math.pi * radius:             # передняя дуга, вверх
            angle = -math.pi / 2 + (distance - straight) / radius
            point = (length_half + radius * math.cos(angle), centre_z + radius * math.sin(angle))
            tangent = (-math.sin(angle), math.cos(angle)); normal = (math.cos(angle), math.sin(angle))
        elif distance < 2 * straight + math.pi * radius:         # верх, назад
            point = (length_half - (distance - straight - math.pi * radius), centre_z + radius)
            tangent = (-1, 0); normal = (0, 1)
        else:                                                    # задняя дуга, вниз
            angle = math.pi / 2 + (distance - 2 * straight - math.pi * radius) / radius
            point = (-length_half + radius * math.cos(angle), centre_z + radius * math.sin(angle))
            tangent = (-math.sin(angle), math.cos(angle)); normal = (math.cos(angle), math.sin(angle))
        result.append((np.array(point), np.array(tangent, dtype=float), np.array(normal, dtype=float)))
    return result


def hydraulic(part, start, end, barrel_radius, rod_radius, share=0.58, barrel='machine_yellow'):
    """гидроцилиндр: гильза с проушиной, хромированный шток, вилка на конце"""
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    direction = end - start
    length = np.linalg.norm(direction)
    unit = direction / length
    split = start + unit * length * share
    cyl(part, barrel, start + unit * 2.5, split, barrel_radius, 18)
    mr.tube_ring(part, 'chassis', split - unit * 2.0, unit, 2.0, barrel_radius + 0.5, rod_radius, 18)
    cyl(part, 'chrome', split - unit * 1.0, end - unit * 2.5, rod_radius, 16)
    across = np.cross(unit, (0, 1, 0)) if abs(unit[1]) < 0.9 else np.array([1.0, 0, 0])
    for point in (start, end):
        cyl(part, 'chassis', point - np.array([0, barrel_radius * 0.9, 0]), point + np.array([0, barrel_radius * 0.9, 0]),
            barrel_radius * 0.75, 14)
        cyl(part, 'steel_bare', point - np.array([0, barrel_radius * 1.3, 0]), point + np.array([0, barrel_radius * 1.3, 0]),
            barrel_radius * 0.35, 10)
    # штуцеры и шланги на гильзе
    for fraction in (0.15, 0.85):
        fitting = start + unit * (2.5 + (length * share - 2.5) * fraction) + np.array([0, 0, barrel_radius])
        cyl(part, 'steel_bare', fitting, fitting + np.array([0, 0, 1.2]), 0.7, 8)


def pin(part, centre, half_width, radius):
    centre = np.asarray(centre, dtype=float)
    cyl(part, 'steel_bare', centre - np.array([0, half_width, 0]), centre + np.array([0, half_width, 0]), radius, 14)
    for sign in (-1, 1):
        cyl(part, 'chassis', centre + np.array([0, sign * half_width, 0]), centre + np.array([0, sign * (half_width + 0.8), 0]),
            radius * 1.5, 14)


def excavator():
    """гусеничный экскаватор: ходовая (рамы, ведущие звёздочки с зубьями, натяжные колёса,
    опорные и поддерживающие катки, звенья гусениц с грунтозацепами, центральная рама,
    опорно-поворотный круг), поворотная платформа (капот двигателя с жалюзи, боковые двери
    с ручками, выхлопная труба с колпачком, воздухоочиститель, противовес с полосами и
    надписью, поручни, ступени, зеркала, рабочие фары), кабина с каркасом, стёклами со всех
    сторон, решёткой на крыше, дворником; внутри - кресло, пульты с джойстиками, монитор.
    Стрела коробчатого сечения изогнутая, рукоять, два цилиндра стрелы, цилиндр рукояти,
    цилиндр ковша, тяги, оси с гайками, шланги; ковш с боковинами, днищем, режущей кромкой,
    пятью зубьями и грунтом внутри."""
    part = mr.Part()
    decals = []
    # ---------------- ходовая
    for side in (-1, 1):
        y0, y1 = side * 32, side * 50
        mid = side * 41
        frame_outline = [(-58, 8), (58, 8), (66, 14), (60, 22), (-60, 22), (-66, 14)]
        plate_xz(part, 'chassis', frame_outline, side * 34, side * 48, 0.8)
        # натяжное колесо спереди, ведущая звёздочка сзади
        cyl(part, 'chassis', (62, side * 33, 14), (62, side * 49, 14), 10.5, 24)
        cyl(part, 'steel_bare', (62, side * 49, 14), (62, side * 50.5, 14), 4.0, 14)
        cyl(part, 'chassis', (-62, side * 34, 14.5), (-62, side * 48, 14.5), 10.0, 24)
        for tooth in range(12):
            angle = 2 * math.pi * tooth / 12
            direction = np.array([math.cos(angle), 0, math.sin(angle)])
            centre = np.array([-62, mid, 14.5]) + direction * 11.0
            obox(part, 'track_steel', centre, direction, (0, 1, 0), (1.6, 6.0, 1.4), 0.3)
        box(part, 'chassis', -70, side * 46, 8, -58, side * 51, 22, 1.0)                    # бортовой редуктор
        cyl(part, 'chassis', (-62, side * 48, 14.5), (-62, side * 52, 14.5), 6.0, 18)
        # катки
        for x in np.linspace(-44, 44, 7):
            cyl(part, 'steel_bare', (x, side * 35, 6.5), (x, side * 47, 6.5), 5.0, 16)
            cyl(part, 'chassis', (x, side * 33.5, 6.5), (x, side * 48.5, 6.5), 2.0, 10)
        for x in (-22, 22):
            cyl(part, 'steel_bare', (x, side * 36, 25.5), (x, side * 46, 25.5), 3.2, 14)
        # звенья гусеницы
        for point, tangent, normal in track_path(62, 13.0, 0.0):
            centre = np.array([point[0], mid, point[1]])
            along = np.array([tangent[0], 0, tangent[1]])
            outward = np.array([normal[0], 0, normal[1]])
            obox(part, 'track_steel', centre, along, (0, 1, 0), (3.4, 9.0, 0.8), 0.25)
            obox(part, 'track_steel', centre + outward * 1.6 - along * 1.6, along, (0, 1, 0), (0.5, 9.0, 1.0), 0.2)
            obox(part, 'chassis', centre - outward * 1.6, along, (0, 1, 0), (3.0, 2.6, 0.9), 0.2)
        # ступень на раме
        box(part, 'grille', 20, side * 48, 22, 34, side * 52, 23.5, 0.3)
        mr.decal(part, 'triangle', (0, side * 48.05, 15), (0, side, 0), (0, 0, 1), 6, 5.4, depth=1.0)
    box(part, 'chassis', -30, -34, 12, 30, 34, 26, 1.5)                                          # центральная рама
    cyl(part, 'chassis', (0, 0, 26), (0, 0, 30), 30, 36)
    mr.tube_ring(part, 'steel_bare', (0, 0, 29.5), (0, 0, 1), 1.0, 31, 26, 36)

    # ---------------- поворотная платформа
    box(part, 'machine_yellow', -60, -47, 30, 58, 47, 35, 1.0)
    # капот и кожух двигателя справа
    box(part, 'machine_yellow', -52, -47, 35, 30, -6, 60, 2.2)
    for x in range(-44, -12, 4):
        box(part, 'grille', x, -40, 60, x + 2.4, -12, 60.8, 0.3)                              # жалюзи сверху
    for side_x0, side_x1 in ((-48, -24), (-20, 4), (8, 26)):
        box(part, 'machine_yellow', side_x0, -47.6, 38, side_x1, -47, 57, 0.4)                # двери
        box(part, 'chassis', side_x0 - 0.6, -47.4, 38, side_x0, -46.9, 57, 0.1)
        box(part, 'chrome', side_x1 - 5, -48.2, 46, side_x1 - 2, -47.4, 48, 0.2)
    for z in range(40, 55, 3):
        box(part, 'grille', -44, -47.8, z, -28, -47.2, z + 1.6, 0.2)                          # решётка радиатора
    # левая часть за кабиной
    box(part, 'machine_yellow', -52, 6, 35, 2, 47, 58, 2.2)
    box(part, 'machine_yellow', -40, 47, 38, -14, 47.6, 55, 0.4)
    box(part, 'chrome', -19, 47.6, 45, -16, 48.4, 47, 0.2)
    # противовес: скруглённая корма
    back = []
    for angle in np.linspace(-90, 90, 13):
        x = -54 - 22 * math.cos(math.radians(angle))
        y = 47 * math.sin(math.radians(angle))
        back += [(x, y, 31), (x + 1.5, y * 0.96, 63)]
    back += [(-52, -47, 31), (-52, 47, 31), (-52, -45, 63), (-52, 45, 63)]
    mr.hull(part, 'machine_yellow', back)
    # полосы на углах кормы: лежат на скруглении (касательная к дуге противовеса)
    for side in (-1, 1):
        angle = math.radians(side * 62)
        surface = np.array([-54 - 22 * math.cos(angle) - 0.4, 47 * math.sin(angle), 47.0])
        tangent = np.array([22 * math.sin(angle), 47 * math.cos(angle), 0.0])
        normal = np.array([-47 * math.cos(angle), 22 * math.sin(angle), 0.0])
        normal /= np.linalg.norm(normal)
        obox(part, 'hazard', surface + normal * 0.3, tangent, normal, (7, 0.4, 12), 0.2)
    text_decal(part, (-76.2, 0, 52), (-1, 0, 0), (0, 0, 1), 24, 6, ['EK-220'], (24, 24, 24))
    # выхлоп, воздухоочиститель, поручни
    cyl(part, 'chassis', (-30, -30, 60), (-30, -30, 80), 2.0, 14)
    mr.lathe(part, 'chassis', (-30, -30, 80), (0, 0, 1), [(0.0, 3.4), (0.6, 3.6), (0.9, 0.0)], 14)
    cyl(part, 'machine_yellow', (-16, -20, 60), (-16, -20, 68), 5.0, 20)
    mr.lathe(part, 'chassis', (-16, -20, 68), (0, 0, 1), [(0.0, 5.6), (1.6, 5.6), (2.2, 0.0)], 20)
    handrail(part, [(-48, -44, 70), (24, -44, 70), (24, -10, 70)], 'machine_yellow', 0.8, ((0, 60), (1, 60), (2, 60)))
    handrail(part, [(-50, 44, 68), (-4, 44, 68)], 'machine_yellow', 0.8, ((0, 58), (1, 58)))
    for step_z in (36, 46):
        box(part, 'grille', 32, -47, step_z, 46, -42, step_z + 1.5, 0.3)
    # зеркала
    for anchor, tip in (((44, 45, 92), (48, 52, 96)), ((28, -44, 70), (34, -50, 80))):
        beam(part, 'chassis', anchor, tip, 1.2)
        box(part, 'chassis', tip[0] - 1, tip[1] - 2.5, tip[2] - 5, tip[0] + 1, tip[1] + 2.5, tip[2] + 5, 0.6)
        box(part, 'chrome', tip[0] + 0.9, tip[1] - 2.1, tip[2] - 4.5, tip[0] + 1.3, tip[1] + 2.1, tip[2] + 4.5, 0.1)

    # ---------------- кабина
    x0, x1, y0, y1 = 4, 46, 8, 45
    floor, belt, roof = 35, 47, 96
    box(part, 'machine_yellow', x0, y0, floor, x1, y1, belt, 1.6)
    for x, y in ((x1 - 1.5, y0 + 1.5), (x1 - 1.5, y1 - 1.5), (x0 + 1.5, y0 + 1.5), (x0 + 1.5, y1 - 1.5), (24, y1 - 1.2)):
        top_x = x - 3 if x > 40 else x
        beam(part, 'chassis', (x, y, belt), (top_x, y, roof), 2.6, 2.6)
    box(part, 'machine_yellow', x0 - 0.5, y0 - 0.5, roof - 1, x1 - 2.5, y1 + 0.5, roof + 2.5, 1.2)
    for x in range(x0 + 4, x1 - 4, 6):
        box(part, 'chassis', x, y0 + 1, roof + 2.5, x + 1.4, y1 - 1, roof + 4.5, 0.3)             # решётка на крыше
    box(part, 'chassis', x0 + 2, y0 + 1, roof + 4, x1 - 6, y0 + 2.4, roof + 5, 0.3)
    box(part, 'chassis', x0 + 2, y1 - 2.4, roof + 4, x1 - 6, y1 - 1, roof + 5, 0.3)
    # стёкла: перед (низ и верх), двери, правый бок, зад
    pane(part, 'glass_cab', [(x1 - 0.8, y0 + 2.8, belt + 1), (x1 - 0.8, y1 - 2.8, belt + 1), (x1 - 1.6, y1 - 2.8, belt + 13),
                             (x1 - 1.6, y0 + 2.8, belt + 13)])
    pane(part, 'glass_cab', [(x1 - 1.8, y0 + 2.8, belt + 14), (x1 - 1.8, y1 - 2.8, belt + 14), (x1 - 4.2, y1 - 2.8, roof - 1.5),
                             (x1 - 4.2, y0 + 2.8, roof - 1.5)])
    pane(part, 'glass_cab', [(x0 + 2.8, y1 + 0.2, belt + 1), (22.8, y1 + 0.2, belt + 1), (22.8, y1 + 0.2, roof - 1.5),
                             (x0 + 2.8, y1 + 0.2, roof - 1.5)])
    pane(part, 'glass_cab', [(25.4, y1 + 0.2, belt + 1), (x1 - 2.8, y1 + 0.2, belt + 1), (x1 - 4.2, y1 + 0.2, roof - 1.5),
                             (25.4, y1 + 0.2, roof - 1.5)])
    pane(part, 'glass_cab', [(x0 + 2.8, y0 - 0.2, belt + 1), (x1 - 2.8, y0 - 0.2, belt + 1), (x1 - 4.2, y0 - 0.2, roof - 1.5),
                             (x0 + 2.8, y0 - 0.2, roof - 1.5)])
    pane(part, 'glass_cab', [(x0 - 0.2, y0 + 2.8, belt + 8), (x0 - 0.2, y1 - 2.8, belt + 8), (x0 - 0.2, y1 - 2.8, roof - 1.5),
                             (x0 - 0.2, y0 + 2.8, roof - 1.5)])
    box(part, 'chassis', x1 - 2.4, y0 + 3, belt + 12.5, x1 - 0.6, y1 - 3, belt + 14.5, 0.3)    # перекладина переднего окна
    box(part, 'chrome', 20, y1 + 0.2, belt + 16, 22, y1 + 1.2, belt + 21, 0.3)                 # ручка двери
    beam(part, 'chassis', (x1 - 2.2, 24, belt + 15), (x1 - 3.8, 34, roof - 6), 0.6, 0.4)       # дворник
    # внутри
    box(part, 'interior', x0 + 2, y0 + 2, belt - 1, x1 - 2, y1 - 2, belt)
    box(part, 'seat', 14, 20, belt, 28, 34, belt + 8, 2.0)
    box(part, 'seat', 10, 20, belt + 7, 15, 34, belt + 30, 2.0)
    box(part, 'seat', 10.5, 23, belt + 30, 14.5, 31, belt + 35, 1.2)
    for y in (16, 38):
        box(part, 'interior', 14, y - 3, belt, 32, y + 3, belt + 12, 1.0)                      # пульты
        cyl(part, 'seat', (28, y, belt + 12), (28, y, belt + 18), 0.8, 10)
        mr.lathe(part, 'seat', (28, y, belt + 18), (0, 0, 1), [(0, 1.0), (1.2, 1.4), (2.6, 1.0), (3.0, 0.0)], 12)
    box(part, 'grille', x1 - 6, y0 + 3, belt + 14, x1 - 4, y0 + 11, belt + 20, 0.3)            # монитор
    box(part, 'interior', x0 + 2, y0 + 2, roof - 2, x1 - 4, y1 - 2, roof - 1)
    # рабочие фары на крыше
    for y in (14, 39):
        lamp(part, (x1 - 2, y, roof + 1), 1, 2.6, 1.8)
    text_decal(part, (16, y1 + 0.35, belt - 6), (0, 1, 0), (0, 0, 1), 18, 4.5, ['EK-220'], (24, 24, 24))

    # ---------------- стрела, рукоять, цилиндры, ковш
    y_boom0, y_boom1 = -20.0, -4.0
    foot = np.array([36.0, 50.0])
    knee = np.array([120.0, 150.0])
    centre = bezier([foot, (56.0, 128.0), (96.0, 160.0), knee + np.array([6.0, -2.0])], 14)
    widths = list(np.linspace(9.0, 6.5, len(centre)))
    plate_xz(part, 'machine_yellow', ribbon_outline(centre, widths), y_boom0, y_boom1, 1.0)
    # боковые накладки и швы на стреле
    plate_xz(part, 'machine_yellow', ribbon_outline(centre[3:11], [w * 0.7 for w in widths[3:11]]), y_boom0 - 0.5, y_boom0, 0.3)
    plate_xz(part, 'machine_yellow', ribbon_outline(centre[3:11], [w * 0.7 for w in widths[3:11]]), y_boom1, y_boom1 + 0.5, 0.3)
    text_decal(part, (78, y_boom1 + 0.6, 133), (0, 1, 0), (0.45, 0, 1), 34, 7, ['EK-220'], (24, 24, 24))
    text_decal(part, (78, y_boom0 - 0.6, 133), (0, -1, 0), (0.45, 0, 1), 34, 7, ['EK-220'], (24, 24, 24))
    # кронштейны стрелы на платформе
    for y in (y_boom0 - 3, y_boom1 + 1):
        plate_xz(part, 'machine_yellow', [(26, 35), (48, 35), (44, 58), (32, 58)], y, y + 2, 0.4)
    pin(part, (foot[0], -12, foot[1]), 13, 2.4)
    pin(part, (knee[0], -12, knee[1]), 11, 2.4)
    # рукоять: от пятки над коленом вниз к ковшу
    stick = [np.array([104.0, 178.0]), knee, np.array([150.0, 96.0]), np.array([172.0, 40.0])]
    stick_centre = bezier(stick, 10)
    plate_xz(part, 'machine_yellow', ribbon_outline(stick_centre, list(np.linspace(6.0, 4.0, len(stick_centre)))), -18, -6, 0.9)
    # цилиндры
    for y in (-23.5, -0.5):
        hydraulic(part, (50, y, 42), (88, y, 118), 3.2, 1.9)
    hydraulic(part, (82, -12, 148), (102, -12, 182), 3.0, 1.8)
    hydraulic(part, (124, -12, 162), (160, -12, 70), 2.6, 1.6)
    # тяги ковша
    for y in (-17, -7):
        beam(part, 'machine_yellow', (160, y, 70), (174, y, 46), 2.4, 1.6, (0, 1, 0))
        beam(part, 'machine_yellow', (160, y, 70), (166, y, 56), 2.0, 1.4, (0, 1, 0))
    pin(part, (160, -12, 70), 7, 1.6)
    pin(part, (172, -12, 40), 8, 1.8)
    # шланги по стреле и рукояти
    for offset in (-14.5, -9.5):
        mr.hose(part, 'rubber', [(44, offset, 62), (62, offset, 128), (92, offset, 158), (116, offset, 164), (132, offset, 150),
                                 (146, offset, 112)], 0.9, 8)
    # ковш: боковины, днище дугой, режущая кромка, зубья, грунт
    bucket_side = [(170, 44), (184, 46), (196, 30), (200, 6), (190, 0), (174, 4), (164, 18)]
    for y in (-30, 5):
        plate_xz(part, 'track_steel', bucket_side, y, y + 1.6, 0.4)
    shell = bezier([(184, 46), (204, 34), (198, 2), (186, 0)], 8)
    for first, second in zip(shell, shell[1:]):
        a = np.array([first[0], -12.0, first[1]]); b = np.array([second[0], -12.0, second[1]])
        direction = b - a
        obox(part, 'track_steel', (a + b) / 2, direction, (0, 1, 0), (np.linalg.norm(direction) / 2 + 0.4, 18.5, 0.8))
    obox(part, 'steel_bare', (179, -12, 1.5), (-1, 0, 0.25), (0, 1, 0), (7, 18.5, 0.9), 0.2)
    for y in np.linspace(-26, 2, 5):
        mr.hull(part, 'steel_bare', [(172, y - 2.0, 0.5), (172, y + 2.0, 0.5), (172, y - 2.0, 3.0), (172, y + 2.0, 3.0),
                                     (164, y - 0.6, 1.0), (164, y + 0.6, 1.0)])
    mr.hull(part, 'dirt', [(178, -28, 10), (178, 4, 10), (190, -28, 6), (190, 4, 6), (184, -26, 20), (184, 2, 20),
                           (194, -26, 16), (194, 2, 16)])
    box(part, 'track_steel', 182, -30, 40, 188, 6.6, 46, 0.5)
    # рабочая фара на стреле
    lamp(part, (64, -21.5, 120), 1, 2.4, 1.6)
    return part, decals


def main():
    os.makedirs(os.path.join(OUT, 'scripts'), exist_ok=True)
    shader = os.path.join(OUT, 'scripts', 'walker_site_machines.shader')
    if not os.path.exists(shader):
        open(shader, 'w').write('// WALKER: construction machines of wk_site (make_site_machines.py, bake_weapons.py)\n')
    for name, builder, dirt in (('mixer', mixer, 26.0), ('excavator', excavator, 30.0)):
        part, decals = builder()
        write(name, part, part.decals + decals, dirt)


if __name__ == '__main__':
    main()
