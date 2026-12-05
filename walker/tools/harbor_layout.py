"""Расстановка карты WALKER «Harbor» (wk_harbor): общие данные для генератора карты
(make_map_harbor.py) и для проверки баланса (harbor_balance.py).

Поле 3600 x 3600 (PLAY = 1800), при 4,5 единицы на метр (g_unitsPerMetre) 800 м - немного
меньше «Больших маяков» (4000). Синие появляются на севере, красные на юге. Пять маяков: по два
у своей базы, C в центре суши. С востока поле ограничено морем (берег - SHORE): робот, зашедший
в море, идёт по дну, погружается и тонет; гавань с пирсами и кораблями - антураж, туда не пройти
(парапет набережной и невидимые стены). С запада, севера и юга - серые скалы.

Стиль - по скриншотам Ultima Online от пользователя: на севере деревня из брёвен под соломой,
частокол, ели (синие); на юге портовый город из камня и фахверка под черепицей, штабели ящиков
и бочек, лиственные деревья (красные). Карта не симметрична, баланс - по расчёту путей
(harbor_balance.py): длины путей от зон появления до своих маяков, центра и маяков противника
у команд равны с учётом телепортов. Ось равновесия - отражение север-юг (море у обеих команд
на востоке).

Телепорты (05.12.2026, вторая версия, по тактике):
  лунные врата на линии отражения, двусторонние, ничьи: у западных скал (−1600, 0) <-> на площади
      гавани (930, 0) - переброска с западного фланга на восточный мимо центра (и обратно);
  ход подкрепления каждой команды, односторонний: пещера в скалах за своей зоной появления
      выводит к кругу камней на западном фланге перед центром, на своей половине поля
      (синие - (−1240, 330), красные - (−1240, −330)). Вернувшийся в бой робот быстрее попадает
      на фланг и к западным вратам; обратного хода нет, поэтому через пещеру не зайти в тыл
      противнику, а выход - на виду у центра.

Элементы (координаты: центр карты 0, 0; север +y, восток +x):
  house  - дом: середина, размеры (длина вдоль angle, ширина), угол, высота стен, стены
           ('log' брёвна | 'plank' доски | 'timber' фахверк | 'stone' камень), крыша
           ('thatch' солома | 'shingle' серая дранка | 'tile' красная черепица), подъём конька
  fence  - ограда от a до b: толщина, высота, вид ('palisade' частокол | 'stone' каменная со
           столбами | 'rail' жерди)
  tower  - круглая каменная башня с конической крышей (x, y, радиус, высота)
  stack  - штабель ящиков или бочек (середина, размеры, угол, высота, вид 'crates' | 'barrels')
  stone  - стоячий камень (x, y, длина, ширина, угол, высота)
  rock   - глыба серой скалы (многоугольник, высота)
  stilts - вышка на сваях: под ней проходят (x, y, размер, высота пола)
  tree   - дерево (x, y, вид 'pine' | 'oak' | 'dead', высота): ствол непроходим, крона
           закрывает обзор
"""
import math

PLAY = 1800                     # половина игрового поля
HALF = 2560                     # половина всей карты (до оболочки неба); кратна 64
BASE_Z = 24                     # земля на поле
BEACON_RADIUS = 150
ROBOT_RADIUS = 22               # для расчёта проходов: коробка робота 30 x 30 и запас

BEACONS = [('a', -1180, 1170), ('b', 860, 1150), ('c', -200, 0), ('d', -1175, -1160), ('e', 895, -1135)]
SPAWN_Y = 1600
SPAWN_XS = [-640, -420, -200, 20, 240]     # у обеих команд одинаковые x (отражение север-юг)

# ---------------------------------------------------------------- море
# берег (линия воды) с севера на юг; восточнее - море. Между QUAY_Y0 и QUAY_Y1 - набережная
# (каменная стенка, x = QUAY_X), дальше пологие пляжи
QUAY_X = 1180
QUAY_Y0, QUAY_Y1 = 430, -430
SHORE = [(1470, 2560), (1430, 2000), (1400, 1700), (1330, 1450), (1290, 1160), (1320, 900), (1260, 650),
         (1220, 480), (QUAY_X, QUAY_Y0), (QUAY_X, QUAY_Y1), (1230, -490), (1290, -690), (1350, -950), (1300, -1210),
         (1370, -1460), (1430, -1700), (1460, -2000), (1500, -2560)]
SEA_Z = BASE_Z - 6              # поверхность моря
SEA_FLOOR = BASE_Z - 260        # самое глубокое дно
HARBOR_DEPTH = 150              # глубина у набережной


def shore_x(y):
    """x линии воды на высоте y (ломаная SHORE)."""
    for (x0, y0), (x1, y1) in zip(SHORE, SHORE[1:]):
        if min(y0, y1) <= y <= max(y0, y1) and y0 != y1:
            return x0 + (x1 - x0) * (y - y0) / (y1 - y0)
    return SHORE[0][0] if y > 0 else SHORE[-1][0]


def sea_depth(distance):
    """глубина дна под поверхностью моря на расстоянии distance от линии воды (в море):
    у кромки мелко, к 180 единицам робот уходит под воду с головой (waterlevel 3 - вода
    на 50 выше ступней), дальше глубже, до SEA_FLOOR."""
    distance = max(distance, 0.0)
    return min(SEA_Z - SEA_FLOOR, 0.0009 * distance * distance + 0.12 * distance)


# пирсы гавани (антураж): от набережной на восток. (y середины, длина, ширина)
PIERS = [(250, 520, 70), (-190, 600, 80)]
# корабли у пирсов: вид, середина, курс (градусы, 0 - на восток), длина
SHIPS = [('cog', (1560, 345), 8, 400), ('longship', (1600, -60), -4, 330), ('cog_small', (1500, -320), 186, 300)]
# гавань закрыта: невидимые стены вокруг пирсов и кораблей (от набережной до x HARBOR_X1)
HARBOR_X1 = 2000
HARBOR_Y0, HARBOR_Y1 = 560, -520

# ---------------------------------------------------------------- телепорты
# врата: имя, середина, направление лица (градусы: куда выходит прибывший), куда ведут
GATES = [
    dict(name='gate_west', kind='moongate', x=-1600, y=0, facing=0, target='gate_harbor'),
    dict(name='gate_harbor', kind='moongate', x=930, y=0, facing=180, target='gate_west'),
    # пещеры в северных и южных скалах за зонами появления (inward - направление вглубь скалы)
    dict(name='cave_blue', kind='cave', x=-980, y=1810, inward=(0, 1), facing=270, target='exit_blue'),
    dict(name='cave_red', kind='cave', x=-980, y=-1810, inward=(0, -1), facing=90, target='exit_red'),
    # круги камней - только выходы (без триггера)
    dict(name='exit_blue', kind='exit', x=-1240, y=330, facing=-30, target=None),
    dict(name='exit_red', kind='exit', x=-1240, y=-330, facing=30, target=None),
]
GATE_EXIT = 120                 # прибывший появляется на столько перед вратами (вне их триггера)
CAVE_DEPTH = 190                # глубина пещеры в скалу (от входа на краю поля)


def gate(name):
    for data in GATES:
        if data['name'] == name:
            return data
    raise KeyError(name)


def gate_exit(data):
    """точка появления у врат и угол взгляда."""
    angle = math.radians(data['facing'])
    if data['kind'] == 'exit':
        return (data['x'], data['y']), data['facing']
    if data['kind'] == 'cave':
        inward = data['inward']
        return (data['x'] - inward[0] * 80, data['y'] - inward[1] * 80), data['facing']
    return (data['x'] + math.cos(angle) * GATE_EXIT, data['y'] + math.sin(angle) * GATE_EXIT), data['facing']


def gate_entry(data):
    """точка входа (середина триггера); у выхода - None."""
    if data['kind'] == 'exit':
        return None
    if data['kind'] == 'cave':
        inward = data['inward']
        depth = CAVE_DEPTH - 50
        return (data['x'] + inward[0] * depth, data['y'] + inward[1] * depth)
    return (data['x'], data['y'])


# ---------------------------------------------------------------- постройки и укрытия
ELEMENTS = [
    # ================================================= север (синие): деревня из брёвен
    # частокол перед зоной появления: три куска с проходами
    ('fence', dict(name='pal_n1', a=(-1030, 1390), b=(-660, 1372), thick=26, height=110, style='palisade')),
    ('fence', dict(name='pal_n2', a=(-370, 1350), b=(-20, 1355), thick=26, height=110, style='palisade')),
    ('fence', dict(name='pal_n3', a=(150, 1375), b=(520, 1400), thick=26, height=110, style='palisade')),
    # длинный дом под соломой
    ('house', dict(name='hall_n', center=(-640, 1010), size=(360, 140), angle=4, height=120, walls='log',
                   roof='thatch', ridge=90)),
    # изба под соломой к востоку
    ('house', dict(name='hut_n', center=(330, 990), size=(210, 150), angle=14, height=110, walls='log',
                   roof='thatch', ridge=80)),
    # амбар из досок у маяка A
    ('house', dict(name='barn_n', center=(-1500, 780), size=(210, 150), angle=88, height=120, walls='plank',
                   roof='shingle', ridge=80)),
    # рыбацкая хижина у берега (маяк B)
    ('house', dict(name='fishhut_n', center=(1070, 860), size=(150, 110), angle=-20, height=100, walls='plank',
                   roof='thatch', ridge=60)),
    # вышка на сваях к востоку от зоны появления
    ('stilts', dict(name='watch_n', x=640, y=1330, size=90, floor=110)),
    # каменная ограда со столбами между деревней и центром
    ('fence', dict(name='stonewall_n', a=(-300, 690), b=(40, 760), thick=30, height=72, style='stone')),
    ('fence', dict(name='rail_n', a=(-1300, 470), b=(-1000, 560), thick=14, height=60, style='rail')),
    # стог сена и глыбы
    ('rock', dict(name='rock_n1', points=[(-1010, 330), (-890, 300), (-850, 400), (-960, 450)], height=110)),
    ('rock', dict(name='rock_n2', points=[(560, 540), (690, 520), (720, 620), (600, 660)], height=100)),
    ('rock', dict(name='rock_nb', points=[(1150, 1260), (1240, 1230), (1260, 1330), (1170, 1350)], height=90)),
    ('stack', dict(name='hay_n', center=(-120, 1040), size=(120, 90), angle=10, height=80, kind='hay')),
    # кузница из камня под дранкой на западе между деревней и центром
    ('house', dict(name='smithy_n', center=(-620, 470), size=(200, 130), angle=-12, height=110, walls='stone',
                   roof='shingle', ridge=70)),
    # бревенчатый сарай к востоку от центра
    ('house', dict(name='shed_n', center=(380, 330), size=(150, 110), angle=22, height=100, walls='log',
                   roof='thatch', ridge=60)),
    ('stack', dict(name='logs_n', center=(-220, 500), size=(160, 70), angle=-8, height=90, kind='logs')),
    ('fence', dict(name='pal_n4', a=(820, 440), b=(1000, 520), thick=24, height=100, style='palisade')),

    # ================================================= юг (красные): портовый город
    # штабели ящиков и бочек перед зоной появления
    ('stack', dict(name='crates_s1', center=(-860, -1380), size=(300, 60), angle=-3, height=100, kind='crates')),
    ('stack', dict(name='crates_s2', center=(-230, -1360), size=(260, 60), angle=2, height=100, kind='crates')),
    ('stack', dict(name='barrels_s3', center=(330, -1390), size=(300, 60), angle=4, height=90, kind='barrels')),
    # таверна в фахверке
    ('house', dict(name='tavern_s', center=(-620, -1020), size=(330, 160), angle=-6, height=120, walls='timber',
                   roof='tile', ridge=90)),
    # склад из камня у маяка E
    ('house', dict(name='warehouse_s', center=(470, -960), size=(230, 150), angle=-10, height=120, walls='stone',
                   roof='tile', ridge=70)),
    # круглая каменная башня у маяка D
    ('tower', dict(name='tower_s', x=-1490, y=-780, radius=78, height=230)),
    # лодочный сарай у берега (маяк E)
    ('house', dict(name='boathouse_s', center=(1090, -840), size=(150, 110), angle=25, height=100, walls='plank',
                   roof='shingle', ridge=60)),
    # низкая каменная стена между городом и центром
    ('fence', dict(name='stonewall_s', a=(-280, -700), b=(70, -640), thick=30, height=72, style='stone')),
    ('fence', dict(name='rail_s', a=(-1290, -480), b=(-990, -560), thick=14, height=60, style='rail')),
    ('stack', dict(name='crates_s4', center=(-960, -390), size=(130, 110), angle=15, height=100, kind='crates')),
    ('stack', dict(name='barrels_s5', center=(640, -590), size=(120, 100), angle=-8, height=90, kind='barrels')),
    ('rock', dict(name='rock_se', points=[(1160, -1280), (1250, -1250), (1270, -1350), (1180, -1370)], height=90)),
    ('stack', dict(name='crates_s6', center=(-100, -1060), size=(110, 90), angle=-12, height=90, kind='crates')),
    # рыночный дом в фахверке на западе между городом и центром
    ('house', dict(name='market_s', center=(-600, -480), size=(190, 140), angle=8, height=110, walls='timber',
                   roof='tile', ridge=70)),
    # штабель ящиков и колодец к востоку от центра
    ('stack', dict(name='crates_s7', center=(400, -330), size=(140, 100), angle=-20, height=100, kind='crates')),
    ('stack', dict(name='barrels_s8', center=(-200, -500), size=(150, 74), angle=10, height=90, kind='barrels')),
    ('tower', dict(name='well_s', x=-430, y=-770, radius=46, height=60)),
    ('fence', dict(name='stonewall_s2', a=(830, -430), b=(1010, -500), thick=28, height=80, style='stone')),

    # ================================================= центр: площадь со стоячими камнями
    ('stone', dict(name='stone_c1', x=-200 + 310, y=170, length=56, width=34, angle=60, height=160)),
    ('stone', dict(name='stone_c2', x=-200 - 300, y=200, length=56, width=34, angle=-50, height=150)),
    ('stone', dict(name='stone_c3', x=-200 + 280, y=-210, length=56, width=34, angle=-55, height=150)),
    ('stone', dict(name='stone_c4', x=-200 - 320, y=-170, length=56, width=34, angle=55, height=160)),
    ('stone', dict(name='stone_c5', x=-200, y=330, length=60, width=34, angle=0, height=140)),
    ('stone', dict(name='stone_c6', x=-200, y=-335, length=60, width=34, angle=0, height=140)),
    # гавань: склад на набережной и дом начальника порта
    ('house', dict(name='harbor_store', center=(1020, 300), size=(190, 110), angle=0, height=120, walls='stone',
                   roof='shingle', ridge=60)),
    ('house', dict(name='harbor_master', center=(1010, -300), size=(160, 120), angle=0, height=110, walls='timber',
                   roof='tile', ridge=70)),
    # западный фланг: глыбы у скал
    ('rock', dict(name='rock_w1', points=[(-1520, 300), (-1400, 260), (-1370, 380), (-1480, 420)], height=110)),
    ('rock', dict(name='rock_w2', points=[(-1520, -300), (-1400, -260), (-1370, -380), (-1480, -420)], height=110)),
]

# деревья: (x, y, вид, высота). Ели - на севере, дубы - на юге, сухие - вдоль фланга
TREES = [
    # север
    (-1400, 1430, 'pine', 230), (-1300, 1500, 'pine', 190), (-980, 620, 'pine', 210), (-1080, 700, 'pine', 170),
    (720, 690, 'pine', 220), (820, 610, 'pine', 180), (1050, 1520, 'pine', 240), (-300, 1530, 'pine', 200),
    (90, 1180, 'pine', 180), (-860, 1500, 'pine', 210), (1150, 1050, 'pine', 190), (-1600, 1100, 'pine', 220),
    (-500, 600, 'oak', 170), (470, 1180, 'pine', 170),
    # юг
    (-1440, -1450, 'oak', 210), (-1050, -640, 'oak', 200), (680, -720, 'oak', 210), (1060, -1550, 'oak', 220),
    (-300, -1540, 'oak', 190), (80, -1210, 'oak', 170), (-850, -1520, 'oak', 200), (1150, -1060, 'oak', 180),
    (-1600, -1120, 'oak', 200), (-470, -600, 'oak', 165), (440, -1230, 'oak', 170),
    # центр и фланги
    (300, 430, 'pine', 170), (280, -440, 'oak', 165), (-760, 100, 'oak', 180), (-780, -120, 'pine', 190),
]


def element(name):
    for kind, data in ELEMENTS:
        if data['name'] == name:
            return kind, data
    raise KeyError(name)


def rectangle(center, size, angle):
    """углы прямоугольника (против часовой стрелки)."""
    cx, cy = center
    length, width = size
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    corners = []
    for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        x, y = u * length / 2, v * width / 2
        corners.append((cx + x * c - y * s, cy + x * s + y * c))
    return corners


def fence_polygon(data):
    a, b = data['a'], data['b']
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    nx, ny = -dy / length * data['thick'] / 2, dx / length * data['thick'] / 2
    return [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)]


def circle(x, y, radius, sides=24):
    return [(x + radius * math.cos(2 * math.pi * k / sides), y + radius * math.sin(2 * math.pi * k / sides))
            for k in range(sides)]


def footprint(kind, data):
    """многоугольник основания элемента (непроходимая часть)."""
    if kind == 'house':
        return rectangle(data['center'], data['size'], data['angle'])
    if kind == 'stack':
        return rectangle(data['center'], data['size'], data['angle'])
    if kind == 'fence':
        return fence_polygon(data)
    if kind == 'tower':
        return circle(data['x'], data['y'], data['radius'])
    if kind == 'stone':
        return rectangle((data['x'], data['y']), (data['length'], data['width']), data['angle'])
    if kind == 'rock':
        return data['points']
    raise KeyError(kind)


def stilt_posts(data):
    """сваи вышки: (x, y) четырёх углов."""
    half = data['size'] / 2 - 8
    return [(data['x'] + sx * half, data['y'] + sy * half) for sx in (-1, 1) for sy in (-1, 1)]


TRUNK_SHARE = {'pine': 0.05, 'oak': 0.075}    # радиус ствола у земли / высота
CROWN_SHARE = {'pine': 0.27, 'oak': 0.4}      # радиус кроны / высота (заслон обзора)

# кусты (антураж, роботы проходят сквозь них): x, y, вид ('mugo' - горная сосна, 'shrub' -
# лиственный куст, 'fern' - низкий куст), размер (поперечник)
BUSHES = [
    # север: у домов, оград, у подножия скал
    (-820, 900, 'shrub', 60), (-470, 920, 'mugo', 70), (-1400, 640, 'mugo', 80), (-1610, 920, 'fern', 50),
    (210, 1080, 'shrub', 55), (470, 920, 'mugo', 60), (-60, 760, 'fern', 45), (-330, 650, 'shrub', 50),
    (1180, 760, 'mugo', 70), (980, 1300, 'shrub', 60), (-1650, 1500, 'mugo', 90), (-1100, 1600, 'fern', 60),
    (600, 1520, 'mugo', 75), (-200, 1700, 'fern', 55), (760, 450, 'shrub', 55), (-900, 300, 'fern', 45),
    (-1580, 230, 'mugo', 70), (1220, 1500, 'mugo', 60),
    # юг
    (-830, -880, 'shrub', 60), (-430, -900, 'shrub', 55), (-1380, -620, 'shrub', 70), (-1620, -900, 'fern', 55),
    (240, -1080, 'mugo', 60), (620, -800, 'shrub', 55), (-60, -760, 'fern', 45), (-330, -640, 'mugo', 55),
    (1190, -720, 'shrub', 60), (960, -1310, 'mugo', 65), (-1640, -1500, 'shrub', 85), (-1100, -1610, 'fern', 60),
    (640, -1530, 'shrub', 70), (-200, -1700, 'fern', 55), (740, -460, 'mugo', 55), (-900, -300, 'fern', 45),
    (-1580, -230, 'shrub', 70), (1230, -1520, 'shrub', 60),
    # центр
    (40, 120, 'fern', 40), (-430, -120, 'fern', 40), (60, -260, 'mugo', 45), (-470, 280, 'shrub', 45),
]
