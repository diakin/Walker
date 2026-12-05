"""Расстановка карты «Орбитальная верфь» (wk_orbital), 05.12.2026: общая для карты и проверки.

Станция в космосе в духе терран StarCraft: две палубы. Нижняя палуба — всё поле; верхние
палубы на 128 выше (робот около 70: снизу на верхнюю видно только у самого края). На верхнюю
палубу поднимаются по пандусам, а спрыгнуть вниз можно с любого края без ограждения. Край
станции не огорожен (06.12.2026): за ним пустота, упавший робот потерян (снизу планета и звёзды).

Расстановка не симметрична, равенство команд держится на встречных выгодах:
  синие (север):  A — на своей палубе у появления; B — внизу на востоке, к нему с выступа
                  своей палубы можно спрыгнуть, а с выступа маяк простреливается сверху;
  красные (юг):   E — на своей палубе; D — на отдельной высокой площадке на западе: дальше от
                  появления, но держится легче (два пандуса, края высокие);
  центр C:        внизу, синим до него ближе; у красных рядом вышка (высокая площадка), с
                  которой C простреливается.
Проверка: orbital_balance.py.
"""
import math

PLAY = 1800                 # половина охватывающего квадрата поля
HALF = 3200                 # половина всей карты (оболочка неба; 06.12.2026: было 2560 - упавший робот с камерой уходят далеко)
BASE_Z = 24                 # нижняя палуба
HIGH = 128                  # высота верхних палуб над нижней
HIGH_Z = BASE_Z + HIGH
RAMP_LENGTH = 400           # пандус на верхнюю палубу (уклон 0,32)
BEACON_RADIUS = 150
ROBOT_RADIUS = 26
RAIL_HEIGHT = 40            # ограждение: роботу по колено, стрелять поверх можно

# край станции (против часовой стрелки)
PLATFORM = [
    (-1150, 1800), (700, 1800), (1300, 1520), (1700, 700), (1540, 120), (1700, -480), (1460, -1500),
    (950, -1800), (-700, -1800), (-1350, -1460), (-1700, -620), (-1520, -20), (-1700, 900), (-1560, 1480),
]

# верхние палубы: многоугольники (против часовой стрелки)
DECKS = {
    # синие: главная палуба на севере и выступ к B на востоке
    'north': [(-1560, 1100), (560, 1100), (860, 860), (1220, 1010), (1240, 1460), (1300, 1520), (700, 1800),
              (-1150, 1800), (-1560, 1480)],
    # красные: главная палуба на юге
    'south': [(-1350, -1460), (-700, -1800), (950, -1800), (1460, -1500), (1500, -1300), (1380, -1120),
              (-1000, -1120)],
    # D: высокая площадка на западе
    'mesa': 'octagon:-1120,-420,370',
    # вышка у центра (красные): с неё простреливается C
    'tower': 'octagon:470,-250,180',
}

# пандусы: (палуба, x, y верхнего края, азимут вниз в градусах, ширина)
RAMPS = [
    ('north', -1320, 1100, 270, 210),   # запад: к D и западной низине
    ('north', -220, 1100, 270, 250),    # центр: к C
    ('north', 420, 1100, 270, 190),     # восток: к B (длиннее, чем спрыгнуть с выступа)
    ('south', 80, -1120, 90, 250),     # центр: к C
    ('south', -760, -1120, 90, 200),    # запад: к D
    ('south', 1320, -1170, 90, 190),    # восток: к B
    ('mesa', -880, -660, 315, 200),     # D: к красным (юго-восток)
    ('mesa', -960, -100, 65, 240),      # D: к северу (синим)
    ('tower', 470, -430, 270, 150),     # вышка: спуск на юг, к красным
]

# ограждение верхних палуб (поверх края, вниз с этих отрезков не спрыгнуть): ломаные
DECK_RAILS = [
    [(-1560, 1100), (-1430, 1100)],     # синие: у западного пандуса
    [(1240, 1460), (1220, 1010)],       # выступ: восточный край над пустотой у края станции
    [(-1000, -1120), (-860, -1120)],    # красные: у западного пандуса
    [(1380, -1120), (1500, -1300)],
]

BEACONS = {'a': (-1000, 1440), 'b': (1320, 400), 'c': (-60, 10), 'd': (-1120, -420), 'e': (980, -1440)}

SPAWNS = {
    'blue': [(-560, 1600), (-360, 1640), (-160, 1600), (40, 1640), (240, 1600)],
    'red': [(-200, -1620), (0, -1580), (200, -1620), (400, -1580), (600, -1620)],
}

# ---------------------------------------------------------------- постройки
# ('hub', x, y, полуширина, высота, поворот)    — массивный командный центр (укрытие, не пройти)
# ('hangar', x, y, длина, ширина, высота, поворот) — ангар
# ('depot', x, y, сторона, поворот)            — склад-коробка: низкое укрытие (72)
# ('bunker', x, y, длина, ширина, поворот)     — бункер (96) с бойницами
# ('turret', x, y)                             — ракетная башня (круг 44)
# ('tank', x, y, радиус, высота)              — цистерна
# ('container', x, y, поворот, ярусов)         — контейнер 160 x 64, ярус 70
# ('barricade', x0, y0, x1, y1)                — броневой щит (64)
# ('mast', x, y, высота)                       — решётчатая мачта (круг 30)
# ('blastwall', x0, y0, x1, y1)                — отбойная стена перед появлением (120)
# Пол постройки — палуба, на которой стоит её середина.

BUILDINGS = [
    # синие: командный центр за появлением закрывает вид с юга на зону появления, склады вдоль
    # края палубы — укрытия для тех, кто держит край
    ('hub', -520, 1360, 190, 210, 0),
    ('hangar', 820, 1470, 300, 180, 150, 0),
    ('depot', -900, 1170, 90, 0), ('depot', 300, 1180, 90, 0), ('depot', 980, 980, 80, 20),
    ('turret', -1430, 1300), ('turret', 1120, 1180),
    ('bunker', -60, 1180, 150, 80, 0),
    ('blastwall', -180, 1480, 360, 1480),
    # красные
    ('hub', 520, -1380, 190, 210, 0),
    ('hangar', -760, -1500, 300, 180, 150, 30),
    ('depot', 760, -1190, 90, 0), ('depot', -300, -1200, 90, 0),
    ('turret', 1330, -1380), ('turret', -1150, -1350),
    ('bunker', 330, -1200, 150, 80, 0),
    ('blastwall', -360, -1490, 180, -1490),
    # D (площадка): щиты по северному краю
    ('barricade', -1300, -220, -1200, -140), ('barricade', -1360, -520, -1360, -380),
    ('tank', -1120, -150, 0, 0),        # заглушка — убирается ниже
    # центр: укрытия вокруг C
    ('container', -380, 300, 15, 2), ('container', 260, 340, -20, 1), ('container', -300, -160, 80, 1),
    ('depot', 180, 0, 100, 10), ('depot', -320, 80, 80, 0),
    ('tank', 900, 200, 110, 190), ('tank', 1040, 60, 80, 150),
    ('mast', 200, 640, 260), ('container', -120, 700, 0, 2),
    # запад
    ('container', -1300, 520, 90, 2), ('container', -1050, 300, 60, 1), ('depot', -1350, 160, 90, 0),
    ('barricade', -700, -300, -520, -420), ('container', -700, 700, 0, 1),
    # восток
    ('container', 1350, -400, 90, 2), ('container', 1060, -700, 30, 1), ('depot', 1460, 560, 90, 0),
    ('barricade', 820, 520, 960, 380), ('depot', 1230, 220, 80, 15), ('barricade', 1400, 230, 1500, 300), ('container', 700, -880, 0, 1),
    # юг середины
    ('container', -250, -780, 0, 1), ('depot', -650, -960, 90, 0), ('mast', 900, -900, 240),
]
BUILDINGS = [item for item in BUILDINGS if not (item[0] == 'tank' and item[3] == 0)]


# ---------------------------------------------------------------- геометрия

def octagon(cx, cy, radius, sides=8):
    return [(cx + radius * math.cos(2 * math.pi * (index + 0.5) / sides),
             cy + radius * math.sin(2 * math.pi * (index + 0.5) / sides)) for index in range(sides)]


def deck_polygon(name):
    shape = DECKS[name]
    if isinstance(shape, str):
        cx, cy, radius = (float(value) for value in shape.split(':')[1].split(','))
        return octagon(cx, cy, radius)
    return shape


def ramp_quad(name, x, y, azimuth, width):
    """пандус: четыре угла (верхний край — первые два), направление вниз."""
    turn = math.radians(azimuth)
    down = (math.cos(turn), math.sin(turn))
    side = (-down[1], down[0])
    inner, outer = -16, RAMP_LENGTH          # заходит под край палубы на 16
    corners = []
    for along, across in ((inner, -width / 2), (inner, width / 2), (outer, width / 2), (outer, -width / 2)):
        corners.append((x + down[0] * along + side[0] * across, y + down[1] * along + side[1] * across))
    return corners, down


def inside(polygon, x, y):
    result = False
    for index in range(len(polygon)):
        ax, ay = polygon[index]
        bx, by = polygon[(index + 1) % len(polygon)]
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            result = not result
    return result


def floor_at(x, y):
    """высота пола: верхняя палуба или нижняя (пандусы — по уклону)."""
    for name in DECKS:
        if inside(deck_polygon(name), x, y):
            return HIGH_Z
    for name, rx, ry, azimuth, width in RAMPS:
        corners, down = ramp_quad(name, rx, ry, azimuth, width)
        if inside(corners, x, y):
            along = (x - rx) * down[0] + (y - ry) * down[1]
            return HIGH_Z - HIGH * min(max(along / RAMP_LENGTH, 0), 1)
    return BASE_Z


def rotated_rect(cx, cy, length, width, turn_degrees):
    turn = math.radians(turn_degrees)
    ax, ay = math.cos(turn), math.sin(turn)
    bx, by = -ay, ax
    return [(cx + sx * length / 2 * ax + sy * width / 2 * bx, cy + sx * length / 2 * ay + sy * width / 2 * by)
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


CONTAINER = (160, 64, 70)
DEPOT_HEIGHT = 72
BUNKER_HEIGHT = 96
BARRICADE = (16, 64)


def footprints():
    """следы построек: ('poly', точки) или ('circle', (x, y, r)), высота над своим полом, пол."""
    result = []
    for item in BUILDINGS:
        kind = item[0]
        x, y = item[1], item[2]
        if kind == 'hub':
            _, _, _, half, height, turn = item
            result.append(('poly', octagon(x, y, half * 1.08), height, floor_at(x, y)))
        elif kind == 'hangar':
            _, _, _, length, width, height, turn = item
            result.append(('poly', rotated_rect(x, y, length, width, turn), height, floor_at(x, y)))
        elif kind == 'depot':
            _, _, _, size, turn = item
            result.append(('poly', rotated_rect(x, y, size, size, turn), DEPOT_HEIGHT, floor_at(x, y)))
        elif kind == 'bunker':
            _, _, _, length, width, turn = item
            result.append(('poly', rotated_rect(x, y, length, width, turn), BUNKER_HEIGHT, floor_at(x, y)))
        elif kind == 'turret':
            result.append(('circle', (x, y, 44), 200, floor_at(x, y)))
        elif kind == 'tank':
            _, _, _, radius, height = item
            result.append(('circle', (x, y, radius), height, floor_at(x, y)))
        elif kind == 'container':
            _, _, _, turn, levels = item
            result.append(('poly', rotated_rect(x, y, CONTAINER[0], CONTAINER[1], turn), CONTAINER[2] * levels, floor_at(x, y)))
        elif kind == 'barricade':
            x1, y1 = item[3], item[4]
            length = math.hypot(x1 - x, y1 - y)
            turn = math.degrees(math.atan2(y1 - y, x1 - x))
            result.append(('poly', rotated_rect((x + x1) / 2, (y + y1) / 2, length, BARRICADE[0], turn), BARRICADE[1],
                           floor_at((x + x1) / 2, (y + y1) / 2)))
        elif kind == 'blastwall':
            x1, y1 = item[3], item[4]
            length = math.hypot(x1 - x, y1 - y)
            turn = math.degrees(math.atan2(y1 - y, x1 - x))
            result.append(('poly', rotated_rect((x + x1) / 2, (y + y1) / 2, length, 24, turn), 120,
                           floor_at((x + x1) / 2, (y + y1) / 2)))
        elif kind == 'mast':
            result.append(('circle', (x, y, 30), item[3], floor_at(x, y)))
    return result
