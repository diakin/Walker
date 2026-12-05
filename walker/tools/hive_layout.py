"""Расстановка карты «Улей» (wk_hive), 05.12.2026: общая для карты и проверки баланса.

Чужая планета в духе зергов StarCraft: пепельная равнина в кольце скал, органический покров
(«слизь») вокруг ульев. Слизь держит ноги любого робота: скорость на ней 60 % (bg_pmove.c,
pm_creepScale; шейдер слизи — surfaceparm flesh). Поле не квадратное: край — скалы по
неровному многоугольнику.

Маяки у команд стоят по-разному, равенство держится на встречных выгодах:
  синие (север):  A — у появления; B — далеко на северо-востоке, но к нему с юга (со стороны
                  красных) можно подойти только через поле слизи у улья;
  красные (юг):   E — у появления; D — на юго-западе на высоком плато (96): склоны крутые,
                  наверх два пологих подъёма — с юго-востока (короткий) и с северо-востока (длинный);
  центр C:        на невысоком холме посреди озера слизи; к холму две тропы без слизи —
                  узкая с северо-запада (синим ближе) и широкая с юга.
Проверка: hive_balance.py.
"""
import math
import numpy as np

PLAY = 1800                 # половина охватывающего квадрата поля
HALF = 2560                 # половина всей карты (оболочка неба)
BASE_Z = 24
BEACON_RADIUS = 150
ROBOT_RADIUS = 26
CREEP_SCALE = 0.6           # скорость на слизи (как pm_creepScale в bg_pmove.c)
MOUND = 40                  # холм C
PLATEAU = 96                # плато D

# край поля (против часовой стрелки): дальше скалы
OUTLINE = [
    (-1760, 1080), (-1320, 1740), (320, 1780), (900, 1520), (1480, 1660), (1780, 900), (1600, -180),
    (1760, -1080), (1320, -1740), (-320, -1780), (-900, -1520), (-1480, -1660), (-1780, -900), (-1600, 180),
]

BEACONS = {'a': (-1230, 1150), 'b': (1160, 960), 'c': (0, 0), 'd': (-1140, -930), 'e': (1250, -1130)}

SPAWNS = {
    'blue': [(-760, 1560), (-560, 1600), (-360, 1560), (-160, 1600), (40, 1560)],
    'red': [(-40, -1560), (160, -1600), (360, -1560), (560, -1600), (760, -1560)],
}

# холм C: центр, радиус вершины, спад
MOUND_SHAPE = ((0, 0), 230, 150)
# плато D: многоугольник вершины, ширина крутого склона, подъёмы (от края наружу)
PLATEAU_POLYGON = [(-1500, -1260), (-860, -1300), (-760, -900), (-900, -620), (-1300, -560), (-1560, -820)]
PLATEAU_EDGE = 44
PLATEAU_RAMPS = [((-900, -1250), (-560, -1440), 200),      # юго-восток: к красным
                 ((-830, -700), (-480, -470), 170)]        # северо-восток: к синим, длиннее путь

# слизь: эллипсы (x, y, полуось x, полуось y, поворот °) — объединение, минус тропы и холм
CREEP = [
    (0, 0, 760, 600, 20),           # озеро вокруг C
    (1180, 420, 560, 300, -12),     # поле у улья к югу от B
    (1400, 180, 260, 260, 0),
    (-1450, 220, 300, 220, 30),     # у западного улья (в стороне от путей)
    (420, -1100, 260, 160, 10),     # маленькое пятно у южного улья
]
# тропы без слизи к холму C: (начало, конец, ширина)
CREEP_PATHS = [((-760, 640), (-120, 120), 150),       # северо-запад, узкая: синим
               ((60, -760), (40, -160), 250)]         # юг, широкая: красным

# ---------------------------------------------------------------- постройки
# ('hive', x, y, радиус, высота, поворот)     — улей: бугристый купол, рёбра, светящиеся устья
# ('spore', x, y, высота, поворот)            — споровая башня: изогнутый стебель и луковица
# ('spines', x, y, радиус, число, поворот)    — гряда изогнутых шипов (укрытие)
# ('ribs', x0, y0, x1, y1, высота)           — рёбра огромного скелета аркой над проходом
# ('eggs', x, y, число)                      — кладка светящихся яиц (без столкновений)
# ('rocks', x, y, высота, радиус)            — глыбы
BUILDINGS = [
    ('hive', 1420, 330, 230, 280, 15),          # улей у B: слизь вокруг
    ('hive', -1470, 380, 200, 240, 200),        # западный улей
    ('hive', 520, -1260, 170, 210, 80),         # южный улей у красных
    ('spore', 760, 980, 300, 30), ('spore', -420, 1120, 260, 200), ('spore', 980, -480, 280, 120),
    ('spore', -620, -280, 300, 300), ('spore', 1520, -620, 240, 60),
    ('spines', -560, 520, 120, 5, 30), ('spines', 520, 260, 110, 4, 200), ('spines', -320, -480, 120, 5, 120),
    ('spines', 420, -560, 100, 4, 330), ('spines', -980, 860, 110, 4, 80), ('spines', 900, 640, 100, 4, 250),
    ('spines', 1300, -820, 110, 4, 160), ('spines', -1280, -300, 110, 5, 20),
    ('ribs', -160, 980, 160, 900, 230), ('ribs', -280, -820, 20, -900, 220),
    ('eggs', 1250, 560, 7), ('eggs', -1300, 520, 6), ('eggs', 260, -1050, 6), ('eggs', 300, 420, 5),
    ('rocks', -820, 1280, 90, 110), ('rocks', 300, 1350, 80, 100), ('rocks', -520, 1330, 150, 160), ('rocks', -80, 1340, 150, 160), ('rocks', -300, -1350, 80, 100),
    ('rocks', 860, -1360, 90, 110), ('rocks', 1480, 1260, 120, 140), ('rocks', -1500, -1300, 120, 140),
    ('rocks', 640, -60, 70, 90), ('rocks', -640, 40, 70, 90),
    # по краю плато D (склон и так непроходим; подъёмы свободны)
    ('rocks', -1540, -1080, 110, 90), ('rocks', -1330, -1300, 100, 90), ('rocks', -1080, -1360, 100, 80),
    ('rocks', -1120, -560, 110, 90), ('rocks', -1460, -640, 110, 90), ('rocks', -760, -860, 90, 70),
]


# ---------------------------------------------------------------- поля

def _noise(x, y, seed, scale):
    """гладкий шум суммой синусов (одинаковый для карты и проверки)."""
    local = np.random.default_rng(seed)
    result = np.zeros(np.shape(x))
    for octave in range(4):
        frequency = 2 * math.pi / scale * 1.9 ** octave
        for _ in range(3):
            angle = local.uniform(0, math.pi)
            phase = local.uniform(0, 2 * math.pi)
            result += np.sin((np.cos(angle) * x + np.sin(angle) * y) * frequency + phase) / (1.8 ** octave)
    return result / 3.0


def _polygon_mask(points, x, y):
    result = np.zeros(np.shape(x), dtype=bool)
    count = len(points)
    for index in range(count):
        ax, ay = points[index]
        bx, by = points[(index + 1) % count]
        crosses = (ay > y) != (by > y)
        with np.errstate(divide='ignore', invalid='ignore'):
            at_x = ax + (y - ay) * (bx - ax) / (by - ay)
        result ^= crosses & (x < at_x)
    return result


def _segment_distance(x, y, first, second):
    ax, ay = first
    bx, by = second
    dx, dy = bx - ax, by - ay
    t = np.clip(((x - ax) * dx + (y - ay) * dy) / max(dx * dx + dy * dy, 1e-9), 0, 1)
    return np.hypot(x - (ax + t * dx), y - (ay + t * dy)), t


def polygon_distance(points, x, y):
    """расстояние до многоугольника: снаружи положительное, внутри отрицательное."""
    distance = np.full(np.shape(x), np.inf)
    for index in range(len(points)):
        distance = np.minimum(distance, _segment_distance(x, y, points[index], points[(index + 1) % len(points)])[0])
    return np.where(_polygon_mask(points, x, y), -distance, distance)


def height(x, y):
    """высота земли (массивы x, y)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    result = BASE_Z + 7 * _noise(x, y, 11, 900) + 2.5 * _noise(x, y, 12, 260)
    # ровно у маяков и зон появления
    flats = [(bx, by, BEACON_RADIUS + 50, 120) for name, (bx, by) in BEACONS.items() if name not in ('c', 'd')]
    flats += [(-360, 1580, 480, 160), (360, -1580, 480, 160)]
    for cx, cy, radius, falloff in flats:
        distance = np.hypot(x - cx, (y - cy) * (1.0 if radius < 300 else 2.0))
        weight = np.clip(1 - (distance - radius) / falloff, 0, 1)
        weight = weight * weight * (3 - 2 * weight)
        result = result * (1 - weight) + BASE_Z * weight
    # холм C
    (cx, cy), top, falloff = MOUND_SHAPE
    distance = np.hypot(x - cx, y - cy)
    weight = np.clip(1 - (distance - top) / falloff, 0, 1)
    weight = weight * weight * (3 - 2 * weight)
    result = result * (1 - weight) + (BASE_Z + MOUND) * weight
    # плато D: крутой склон по краю, два пологих подъёма
    edge = polygon_distance(PLATEAU_POLYGON, x, y)
    plateau = np.clip(1 - edge / PLATEAU_EDGE, 0, 1)
    for start, end, width in PLATEAU_RAMPS:
        distance, t = _segment_distance(x, y, start, end)
        across = np.clip(1 - (distance - width / 2) / 24, 0, 1)
        plateau = np.maximum(plateau, across * (1 - t) * (edge < 400))
    result = np.maximum(result, BASE_Z + PLATEAU * plateau) * (plateau > 0) + result * (plateau <= 0)
    # скалы за краем поля
    outside = polygon_distance(OUTLINE, x, y)
    rise = np.clip((outside + 30) / 200, 0, 1)
    rocks = 320 + 120 * _noise(x, y, 13, 700) + 40 * _noise(x, y, 14, 140)
    result = result + rocks * rise * rise * (3 - 2 * rise) * (1 + 0.6 * np.clip((outside - 170) / 400, 0, 1))
    return result


def creep(x, y):
    """где слизь (массивы x, y): эллипсы с неровным краем, без троп и вершины холма C."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    field = np.full(np.shape(x), -1.0)
    wobble = 0.22 * _noise(x, y, 21, 380)
    for cx, cy, rx, ry, turn in CREEP:
        angle = math.radians(turn)
        dx, dy = x - cx, y - cy
        u = (dx * math.cos(angle) + dy * math.sin(angle)) / rx
        v = (-dx * math.sin(angle) + dy * math.cos(angle)) / ry
        field = np.maximum(field, 1 - (u * u + v * v) + wobble)
    result = field > 0
    for start, end, width in CREEP_PATHS:
        result &= _segment_distance(x, y, start, end)[0] > width / 2
    (cx, cy), top, falloff = MOUND_SHAPE
    result &= np.hypot(x - cx, y - cy) > top + 30
    result &= polygon_distance(OUTLINE, x, y) < -40
    for bx, by in BEACONS.values():
        result &= np.hypot(x - bx, y - by) > BEACON_RADIUS + 40
    return result


def creep_soft(x, y):
    """мягкая маска слизи для рисунка (0..1): та же форма, край размыт внутрь."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    field = np.full(np.shape(x), -1.0)
    wobble = 0.22 * _noise(x, y, 21, 380)
    for cx, cy, rx, ry, turn in CREEP:
        angle = math.radians(turn)
        dx, dy = x - cx, y - cy
        u = (dx * math.cos(angle) + dy * math.sin(angle)) / rx
        v = (-dx * math.sin(angle) + dy * math.cos(angle)) / ry
        field = np.maximum(field, 1 - (u * u + v * v) + wobble)
    soft = np.clip(field / 0.25, 0, 1)
    for start, end, width in CREEP_PATHS:
        soft *= np.clip((_segment_distance(x, y, start, end)[0] - width / 2) / 60, 0, 1)
    (cx, cy), top, falloff = MOUND_SHAPE
    soft *= np.clip((np.hypot(x - cx, y - cy) - top - 30) / 60, 0, 1)
    for bx, by in BEACONS.values():
        soft *= np.clip((np.hypot(x - bx, y - by) - BEACON_RADIUS - 40) / 60, 0, 1)
    return soft


def floor_at(x, y):
    return float(height(np.array([x]), np.array([y]))[0])


def footprints():
    """следы построек: ('circle', (x, y, r)) или ('segment', (a, b, полуширина)), высота над землёй."""
    result = []
    for item in BUILDINGS:
        kind = item[0]
        if kind == 'hive':
            _, x, y, radius, top, _ = item
            result.append(('circle', (x, y, radius * 1.05), top))
        elif kind == 'spore':
            _, x, y, top, _ = item
            result.append(('circle', (x, y, 34), top))
        elif kind == 'spines':
            _, x, y, radius, count, turn = item
            result.append(('circle', (x, y, radius * 0.8), 120))
        elif kind == 'ribs':
            _, x0, y0, x1, y1, top = item
            result.append(('circle', (x0, y0, 30), top))
            result.append(('circle', (x1, y1, 30), top))
        elif kind == 'rocks':
            _, x, y, top, radius = item
            result.append(('circle', (x, y, radius * 0.9), top))
    return result
