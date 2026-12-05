"""План карты WALKER «Золотые шпили» (wk_spires): что где стоит (05.12.2026).

Только данные и следы построек на земле — без геометрии. Его читают:
  make_map_spires.py   — строит карту (браши террас и пандусов, модели построек, столкновения);
  spires_balance.py    — проверяет баланс команд на плоской сетке (пути, обзор, укрытия).

Координаты в единицах игры (1 м = 5 единиц), x — восток, y — север. Поле — квадрат ±PLAY,
за ним до ±CLIP фиолетовый туман (робот в нём гибнет), дальше туман до края карты.

Расстановка не симметрична: у каждой команды свои постройки, но маяки и зоны появления
стоят с поворотом на 180°, а парные места (A и E, B и D, подходы к центру) получили
постройки разного вида с близкими путями, обзором и укрытиями (spires_balance.py).
"""
import math

PLAY = 1700                 # половина поля: дальше начинается туман
CLIP = 2000                 # невидимая стена в глубине тумана (до неё робот не доживает)
HALF = 2560                 # половина всей карты (оболочка неба)
BASE_Z = 24                 # уровень плитки
TERRACE = 48                # высота террас (робот 65-75: по пояс)
RAMP_LENGTH = 192           # длина пандуса на террасу (уклон 0,25)
BEACON_RADIUS = 150
ROBOT_RADIUS = 26           # для проверки проходов

BEACONS = {'a': (-1220, 1220), 'b': (1220, 1220), 'c': (0, 0), 'd': (-1220, -1220), 'e': (1220, -1220)}
SPAWN_Y = 1500
SPAWN_XS = [-400, -200, 0, 200, 400]

# ---------------------------------------------------------------- террасы и пандусы
# терраса: многоугольник (против часовой стрелки) — или круг (center, radius, sides);
# пандус: ('ramp', терраса, азимут наружу в градусах, ширина) — от края террасы наружу.

CENTER_RADIUS = 400

TERRACES = {
    # центр: круглая площадка с маяком C
    'center': {'circle': ((0, 0), CENTER_RADIUS, 24)},
    # B (северо-восток): терраса с арками над пандусами
    'b': {'circle': ((1220, 1220), 290, 12)},
    # D (юго-запад): терраса-подкова с аркадой по внешнему краю
    'd': {'circle': ((-1220, -1220), 300, 16)},
    # север, середина: малая терраса поперёк пути к центру, пандусы с торцов
    'north_mid': {'rect': ((60, 700), 380, 190, 0)},
    # запад, север: приподнятая галерея вдоль фланга
    'west_walk': {'rect': ((-1430, 470), 210, 720, 0)},
}

RAMPS = [
    # центр: с севера один широкий, с юга два узких, с востока и запада по одному
    ('center', 95, 340), ('center', 245, 170), ('center', 295, 170), ('center', 0, 170), ('center', 180, 170),
    # B: с запада и с юга (к A и к центру)
    ('b', 180, 200), ('b', 270, 200),
    # D: с востока и с севера (к E и к центру) — поворот пандусов B на 180°
    ('d', 0, 200), ('d', 90, 200),
    # малая терраса севера: с запада и востока
    ('north_mid', 180, 190), ('north_mid', 0, 190),
    # галерея запада: с юга и с севера
    ('west_walk', 270, 210), ('west_walk', 90, 210),
]

# ---------------------------------------------------------------- постройки
# ('nexus', x, y, радиус, высота, лап, поворот, стиль) — массивное здание (05.12.2026, по образцу
#                                                 Нексуса): ступенчатое ядро, изогнутые лапы с голубыми
#                                                 овалами, парящий кристалл; стиль 0-3 меняет пропорции
# ('spire', x, y, высота, радиус основания, вариант)
# ('arch', x0, y0, x1, y1, высота)            — ноги в (x0, y0) и (x1, y1), проход между ними
# ('dome', x, y, радиус, высота)
# ('pylon', x, y, поворот)                     — золотое основание и парящий кристалл (укрытие)
# ('wall', cx, cy, радиус, азимут от, азимут до, высота, z) — парапет по дуге; z: 0 — на плитке,
#                                                 'terrace:<имя>' — на террасе
# ('crystal', x, y, z)                         — парящий кристалл с кольцом (без столкновений)

# 05.12.2026, третья редакция: город ветхий. Необязательный последний элемент — разрушение:
#   nexus {'claw': n}                 — лапа n обломана, кусок лежит у цоколя;
#   spire {'break': доля, 'fall': °} — верхушка обломана и лежит рядом (азимут падения);
#   arch {'break': (t1, t2), 'side': ±1, 'crystal': 'dark'} — середина обрушилась и лежит сбоку;
#   wall (торец, торец)               — 'round' или 'broken' (излом и обломки);
#   pylon / dome 'dark' | 'fallen'   — кристалл погас (висит) или упал на землю.
# Светятся только пять кристаллов: над центром и над четырьмя массивными зданиями.

BUILDINGS = [
    # ===== четыре массивных здания: по два у команды, места с поворотом на 180°, облик разный
    ('nexus', -700, 960, 245, 470, 6, 15, 0, {'claw': 2}),     # север-запад, между A и центром: классический
    ('nexus', 760, 700, 255, 430, 8, 0, 2, {'flicker': True}),  # север-восток: низкий и широкий, восемь лап; кристалл мигает
    ('nexus', 700, -960, 245, 500, 5, 40, 1, {'claw': 1}),     # юг-восток, между E и центром: высокий, пять лап
    ('nexus', -760, -700, 250, 450, 7, 10, 3, {}),             # юг-запад: двухъярусная корона, семь лап

    # ===== центр
    ('crystal', 0, 0, 470),
    ('wall', 0, 0, 372, 100, 118, 56, 'terrace:center'),     # северо-северо-запад
    ('arch', -209, 268, -300, 160, 230, {'crystal': 'dark'}),    # аркада северо-запада на площадке
    ('arch', -300, 160, -339, 24, 210),
    ('wall', 0, 0, 372, 20, 78, 56, 'terrace:center', ('round', 'broken')),    # северо-восток, обломан
    ('wall', 0, 0, 372, 200, 228, 56, 'terrace:center', ('broken', 'round')),  # юго-запад, обломан
    ('wall', 0, 0, 372, 312, 340, 56, 'terrace:center'),     # юго-восток: короче, но рядом врата
    ('wall', 0, 0, 372, 262, 278, 56, 'terrace:center'),     # юг: между двумя пандусами
    ('spire', 290, -380, 440, 50, 2),                        # врата юго-востока: два шпиля по сторонам
    ('spire', 410, -250, 400, 48, 3),
    ('pylon', -470, 260, 30, 'dark'), ('pylon', 460, -330, 10, 'dark'),      # у подножия: один с севера, один с юга
    ('pylon', 260, -560, 20, 'fallen'), ('pylon', -200, -480, 60, 'fallen'), # юг подножия: обзор с C на юг как на север

    # ===== север (синие)
    ('pylon', 0, 1230, 40, 'fallen'),
    ('wall', -280, 1520, 300, 238, 262, 80, 0, ('round', 'broken')),         # пролом в стене у появления
    ('wall', -280, 1520, 300, 272, 300, 80, 0, ('broken', 'round')),
    ('wall', 280, 1520, 300, 240, 302, 80, 0),
    # A: два шпиля и парапет
    ('spire', -1480, 1380, 540, 62, 0), ('spire', -1200, 860, 400, 50, 1, {'break': 0.45, 'fall': 300}),
    ('wall', -1220, 1220, 300, 285, 350, 80, 0), ('pylon', -1600, 1000, 0, 'dark'),
    # B: арки над пандусами, купол за террасой, парапеты по краю
    ('arch', 972, 1105, 972, 1335, 260, {'crystal': 'dark'}),
    ('arch', 1105, 972, 1335, 972, 260),                     # над пандусами арки целы: обломки закрыли бы подъём
    ('dome', 1500, 1500, 150, 240, 'fallen'),
    ('wall', 1220, 1220, 256, 10, 70, 56, 'terrace:b'), ('wall', 1220, 1220, 256, 110, 160, 56, 'terrace:b'),
    # северо-запад середины: две арки и шпиль
    ('arch', -980, 300, -900, 470, 250), ('arch', -900, 470, -790, 620, 250, {'break': (0.36, 0.80), 'side': 1}),
    ('spire', -1080, 640, 420, 50, 3),
    # малая терраса: парапет на южном краю
    ('wall', 60, 215, 400, 80, 100, 56, 'terrace:north_mid'),
    # запад: галерея (парапет по западному краю), шпиль южнее
    ('wall', -1700, 470, 290, -50, 50, 56, 'terrace:west_walk'),
    ('spire', -1440, -380, 420, 52, 0, {'break': 0.5, 'fall': 20}),
    # восток севернее середины
    ('spire', 1450, 300, 420, 52, 2, {'break': 0.5, 'fall': 200}), ('wall', 1540, 760, 220, 200, 250, 80, 0),

    # ===== юг (красные)
    ('arch', -440, -1230, -150, -1230, 240, {'crystal': 'dark'}), ('arch', 150, -1230, 440, -1230, 240),
    ('wall', 0, -1530, 330, 60, 84, 80, 0, ('round', 'broken')),             # пролом в стене у появления
    ('wall', 0, -1530, 330, 95, 120, 80, 0, ('broken', 'round')),
    # E: купол, шпиль, парапет
    ('dome', 1470, -1470, 185, 270, 'dark'), ('spire', 1180, -840, 400, 50, 1, {'break': 0.45, 'fall': 120}),
    ('wall', 1220, -1220, 300, 105, 170, 80, 0),
    # D: аркада по внешнему краю террасы
    ('arch', -1440, -1080, -1490, -1300, 220), ('arch', -1490, -1300, -1320, -1480, 220, {'crystal': 'dark'}),
    ('wall', -1220, -1220, 272, 300, 345, 56, 'terrace:d'), ('wall', -1220, -1220, 272, 115, 150, 56, 'terrace:d'),
    ('spire', -900, -1560, 520, 60, 0), ('pylon', -1480, -1480, 0, 'dark'), ('pylon', -1560, -900, 40, 'fallen'),
    # юг середины: двое врат
    ('arch', -260, -640, -60, -700, 270, {'crystal': 'dark'}), ('arch', 60, -700, 260, -760, 270),
    ('wall', 0, -1000, 260, 70, 110, 80, 0),
    # юго-восток середины: парапет
    ('wall', 1000, -480, 240, 150, 210, 80, 0),
    # восток южнее середины: арки вдоль фланга
    ('arch', 1430, -260, 1430, -500, 250), ('arch', 1430, -500, 1430, -740, 250, {'break': (0.34, 0.78), 'side': -1}),
    ('wall', 1640, -500, 200, 140, 220, 80, 0),
]


# ---------------------------------------------------------------- следы на земле

def circle(center, radius, sides):
    cx, cy = center
    return [(cx + radius * math.cos(2 * math.pi * (index + 0.5) / sides),
             cy + radius * math.sin(2 * math.pi * (index + 0.5) / sides)) for index in range(sides)]


def terrace_polygon(name):
    item = TERRACES[name]
    if 'circle' in item:
        return circle(*item['circle'])
    (cx, cy), length, width, angle = item['rect']
    turn = math.radians(angle)
    ax, ay = math.cos(turn), math.sin(turn)
    bx, by = -ay, ax
    return [(cx + sx * length / 2 * ax + sy * width / 2 * bx, cy + sx * length / 2 * ay + sy * width / 2 * by)
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def terrace_edge_distance(name, azimuth):
    """расстояние от центра террасы до её края по азимуту (для пандусов)."""
    item = TERRACES[name]
    if 'circle' in item:
        _, radius, sides = item['circle']
        return radius * math.cos(math.pi / sides)
    _, length, width, angle = item['rect']
    local = math.radians(azimuth - angle)
    along, across = abs(math.cos(local)), abs(math.sin(local))
    return min(length / 2 / along if along > 1e-6 else 1e9, width / 2 / across if across > 1e-6 else 1e9)


def terrace_center(name):
    item = TERRACES[name]
    return item['circle'][0] if 'circle' in item else item['rect'][0]


def ramp_quad(name, azimuth, width):
    """пандус: четыре угла (у террасы — первые два) и направление наружу."""
    cx, cy = terrace_center(name)
    edge = terrace_edge_distance(name, azimuth)
    turn = math.radians(azimuth)
    out = (math.cos(turn), math.sin(turn))
    side = (-out[1], out[0])
    inner = edge - 12                       # заходит под край террасы
    outer = edge + RAMP_LENGTH
    corners = []
    for along, across in ((inner, -width / 2), (inner, width / 2), (outer, width / 2), (outer, -width / 2)):
        corners.append((cx + out[0] * along + side[0] * across, cy + out[1] * along + side[1] * across))
    return corners, out, edge


def arc_points(cx, cy, radius, start, end, step=8.0):
    """точки дуги по азимутам (градусы, против часовой) с шагом не больше step градусов."""
    span = (end - start) % 360 or 360
    count = max(2, int(math.ceil(span / step)) + 1)
    return [(cx + radius * math.cos(math.radians(start + span * index / (count - 1))),
             cy + radius * math.sin(math.radians(start + span * index / (count - 1)))) for index in range(count)]


NEXUS_FOOT = 1.08           # след массивного здания: невидимая стена по краю цоколя и лап
SPIRE_FOOT = 1.15           # след шпиля: доля радиуса основания (с расширением у земли)
ARCH_LEG = 26               # радиус следа ноги арки
PYLON_FOOT = 42
WALL_THICKNESS = 24


def footprints():
    """следы препятствий: (тип, многоугольник или круг, высота над своим полом, пол)."""
    result = []
    for item in BUILDINGS:
        kind = item[0]
        if kind == 'nexus':
            _, x, y, radius, height = item[:5]
            result.append(('circle', (x, y, radius * NEXUS_FOOT), height, 0))
        elif kind == 'spire':
            _, x, y, height, radius, _ = item[:6]
            damage = item[6] if len(item) > 6 else {}
            if 'break' in damage:
                # стоит обломок, верхушка лежит: полоса от 1,9 радиуса по азимуту падения
                result.append(('circle', (x, y, radius * SPIRE_FOOT), height * damage['break'], 0))
                fall = math.radians(damage['fall'])
                length = height * (1 - damage['break'])
                first = (x + math.cos(fall) * radius * 1.9, y + math.sin(fall) * radius * 1.9)
                second = (first[0] + math.cos(fall) * length, first[1] + math.sin(fall) * length)
                result.append(('segment', (first, second, radius * 0.45), radius * 0.9, 0))
            else:
                result.append(('circle', (x, y, radius * SPIRE_FOOT), height, 0))
        elif kind == 'arch':
            _, x0, y0, x1, y1, height = item[:6]
            damage = item[6] if len(item) > 6 else {}
            result.append(('circle', (x0, y0, ARCH_LEG), height, 0))
            result.append(('circle', (x1, y1, ARCH_LEG), height, 0))
            if 'break' in damage:
                chord = math.hypot(x1 - x0, y1 - y0)
                across = (-(y1 - y0) / chord, (x1 - x0) / chord)
                side = damage.get('side', 1)
                cx, cy = (x0 + x1) / 2 + across[0] * side * 48, (y0 + y1) / 2 + across[1] * side * 48
                half = chord * 0.3
                along = ((x1 - x0) / chord, (y1 - y0) / chord)
                result.append(('segment', ((cx - along[0] * half, cy - along[1] * half), (cx + along[0] * half, cy + along[1] * half), 20),
                               40, 0))
        elif kind == 'dome':
            _, x, y, radius, height = item[:5]
            result.append(('circle', (x, y, radius), height, 0))
        elif kind == 'pylon':
            _, x, y = item[:3]
            result.append(('circle', (x, y, PYLON_FOOT), 96, 0))
        elif kind == 'wall':
            _, cx, cy, radius, start, end, height, base = item[:8]
            floor = 0 if base == 0 else 1
            points = arc_points(cx, cy, radius, start, end)
            for first, second in zip(points, points[1:]):
                result.append(('segment', (first, second, WALL_THICKNESS / 2), height, floor))
    return result
