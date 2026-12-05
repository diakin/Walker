"""Расстановка карты WALKER «Inferno» (wk_inferno): общие данные для генератора карты
(make_map_inferno.py) и для проверки баланса (inferno_balance.py).

Поле 3400 x 3400 (PLAY = 1700), масштаб игры 4,5 единицы на метр (g_unitsPerMetre): 755 м.
Синие появляются на севере, красные на юге. Пять маяков: по два у своей базы, C в центре.
С востока поле ограничено лавовым провалом (край - RIM), лава общая для обеих команд.

Карта не симметрична: на севере руины цитадели (камень, стены с арками, аркада), на юге руины
базы (металл, бункер с арками, баки, баррикады); в центре врата из двух колонн с аркой над
маяком C и гигантский скелет демона. Баланс - по расчёту путей (inferno_balance.py): длины
путей от зон появления до своих маяков, до центра и до маяков противника у команд равны.

Элементы (все координаты - центр карты 0, 0; север +y, восток +x):
  wall    - стена от (x0, y0) до (x1, y1), толщина, высота, проёмы-арки (доля длины, ширина,
            высота проёма), стиль ('stone' | 'brick' | 'metal')
  box     - многоугольник основания и высота (постройка без проходов), стиль
  pillar  - колонна (x, y, радиус, высота, стиль)
  tank    - круглый бак (x, y, радиус, высота)
"""
import math

PLAY = 1700                     # половина игрового поля
HALF = 2432                     # половина всей карты (до оболочки неба); кратна 64
BASE_Z = 24                     # земля на поле
BEACON_RADIUS = 150
ROBOT_RADIUS = 22               # для расчёта проходов: коробка робота 30 x 30 и запас
PASSABLE_ARCH = 96              # проём ниже этого роботу не пройти (коробка 56, модель до 75)

BEACONS = [('a', -1110, 1120), ('b', 945, 1128), ('c', -120, 0), ('d', -1110, -1110), ('e', 958, -1178)]
SPAWN_Y = 1530
SPAWN_XS = [-440, -220, 0, 220, 440]

# край лавового провала (западная бровка) с севера на юг; восточнее - провал до дальней скалы
RIM = [(1470, 2432), (1470, 1760), (1420, 1460), (1350, 1180), (1395, 880), (1300, 560), (1350, 250),
       (1265, -60), (1335, -360), (1415, -690), (1375, -1010), (1365, -1290), (1405, -1560), (1470, -1760),
       (1470, -2432)]
FAR_CLIFF_X = 2050              # восточная стена провала (за границей поля)
LAVA_Z = BASE_Z - 92            # поверхность лавы
LAVA_FLOOR = BASE_Z - 116       # дно под лавой (робот идёт по нему, погружаясь)

ELEMENTS = [
    # ---------------------------------------------------------------- север (синие): цитадель
    # стена перед зоной появления: два проёма слева, один широкий справа
    ('wall', dict(name='gate_w', a=(-760, 1270), b=(-170, 1270), thick=40, height=150, style='stone',
                  arches=[(0.28, 130, 128), (0.72, 130, 128)])),
    ('wall', dict(name='gate_e', a=(140, 1300), b=(660, 1300), thick=40, height=150, style='stone',
                  arches=[(0.5, 170, 140)])),
    # руины храма: прямоугольник без крыши, арки в каждой стене (север и юг по три, торцы по одной)
    ('wall', dict(name='temple_n', a=(-700, 760), b=(-300, 760), thick=36, height=160, style='brick',
                  arches=[(0.2, 104, 120), (0.5, 104, 120), (0.8, 104, 120)])),
    ('wall', dict(name='temple_s', a=(-700, 520), b=(-300, 520), thick=36, height=160, style='brick',
                  arches=[(0.2, 104, 120), (0.5, 104, 120), (0.8, 104, 120)], broken=0.62)),
    ('wall', dict(name='temple_w', a=(-718, 502), b=(-718, 778), thick=36, height=160, style='brick',
                  arches=[(0.5, 120, 124)])),
    ('wall', dict(name='temple_e', a=(-282, 502), b=(-282, 778), thick=36, height=160, style='brick',
                  arches=[(0.5, 120, 124)], broken=0.4)),
    # аркада (акведук) с севера на юг между маяком B и центром: пять арок
    ('wall', dict(name='arcade', a=(560, 380), b=(560, 960), thick=44, height=176, style='stone',
                  arches=[(0.1, 92, 132), (0.3, 92, 132), (0.5, 92, 132), (0.7, 92, 132), (0.9, 92, 132)])),
    # колонны у маяка A и обломок стены на западном фланге
    ('pillar', dict(name='obelisk_a1', x=-930, y=900, radius=34, height=230, style='stone')),
    ('pillar', dict(name='obelisk_a2', x=-1360, y=880, radius=34, height=190, style='stone')),
    ('wall', dict(name='flank_nw', a=(-1480, 420), b=(-1240, 300), thick=40, height=140, style='brick',
                  arches=[(0.55, 110, 118)], broken=0.7)),
    ('box', dict(name='altar_n', points=[(190, 620), (330, 620), (330, 700), (190, 700)], height=70, style='brick')),
    ('box', dict(name='crypt_ne', points=[(1040, 820), (1190, 790), (1215, 900), (1065, 930)], height=130,
                 style='stone')),
    # упавшая колонна-колосс на главной аллее (три барабана), обломок стены, часовня у лавы
    ('box', dict(name='drum_n1', points=[(-150, 860), (-10, 860), (-10, 920), (-150, 920)], height=58, style='stone')),
    ('box', dict(name='drum_n2', points=[(10, 880), (130, 910), (116, 968), (-4, 938)], height=58, style='stone')),
    ('pillar', dict(name='column_base_n', x=200, y=980, radius=46, height=96, style='stone')),
    ('wall', dict(name='ruin_n', a=(260, 1060), b=(440, 990), thick=36, height=130, style='brick', arches=[],
                  broken=0.5)),
    ('box', dict(name='chapel_e', points=[(900, 380), (1060, 400), (1050, 540), (890, 520)], height=150,
                 style='brick')),
    # обломки вокруг центра с севера: низкая стена дугой
    ('wall', dict(name='ruin_cn1', a=(-330, 330), b=(-130, 380), thick=34, height=110, style='stone', arches=[],
                  broken=0.55)),
    ('wall', dict(name='ruin_cn2', a=(40, 370), b=(200, 300), thick=34, height=110, style='stone', arches=[])),
    ('box', dict(name='head_n', points=[(-230, 240), (-120, 228), (-112, 300), (-222, 316)], height=90,
                 style='stone')),

    # ---------------------------------------------------------------- юг (красные): база
    # баррикады из металлических плит перед зоной появления
    ('wall', dict(name='barricade_w', a=(-720, -1290), b=(-200, -1310), thick=40, height=140, style='metal',
                  arches=[(0.3, 130, 116), (0.75, 130, 116)])),
    ('wall', dict(name='barricade_e', a=(120, -1280), b=(640, -1270), thick=40, height=140, style='metal',
                  arches=[(0.5, 170, 126)])),
    # бункер с арочными воротами с севера и юга, крыша обрушена (стены без верха)
    ('wall', dict(name='bunker_n', a=(-640, -560), b=(-290, -560), thick=40, height=150, style='metal',
                  arches=[(0.5, 160, 132)])),
    ('wall', dict(name='bunker_s', a=(-640, -800), b=(-290, -800), thick=40, height=150, style='metal',
                  arches=[(0.5, 160, 132)])),
    ('wall', dict(name='bunker_w', a=(-660, -580), b=(-660, -780), thick=40, height=150, style='metal',
                  arches=[(0.5, 110, 120)])),
    ('wall', dict(name='bunker_e', a=(-270, -580), b=(-270, -780), thick=40, height=150, style='metal',
                  arches=[])),
    # баки у маяка E и трубы
    ('tank', dict(name='tank_e1', x=760, y=-830, radius=70, height=150)),
    ('tank', dict(name='tank_e2', x=1150, y=-870, radius=56, height=120)),
    ('box', dict(name='crates_s', points=[(180, -700), (330, -680), (320, -600), (170, -620)], height=80,
                 style='metal')),
    # одиночная разрушенная арка между маяком E и центром
    ('wall', dict(name='lone_arch', a=(540, -420), b=(560, -900), thick=44, height=176, style='stone',
                  arches=[(0.25, 120, 140), (0.75, 120, 140)], broken=0.82)),
    ('wall', dict(name='flank_sw', a=(-1470, -380), b=(-1230, -300), thick=40, height=140, style='metal',
                  arches=[(0.45, 110, 118)])),
    ('pillar', dict(name='antenna_d', x=-890, y=-900, radius=30, height=220, style='metal')),
    ('box', dict(name='generator_d', points=[(-1420, -870), (-1300, -870), (-1300, -790), (-1420, -790)],
                 height=110, style='metal')),
    # на главной аллее: разбитый транспортёр и штабель контейнеров, обломок стены
    ('box', dict(name='crawler_s', points=[(-170, -820), (40, -840), (48, -740), (-162, -720)], height=96,
                 style='metal')),
    ('box', dict(name='containers_s', points=[(200, -1010), (380, -1010), (380, -940), (200, -940)], height=120,
                 style='metal')),
    ('wall', dict(name='ruin_s', a=(-420, -1040), b=(-250, -980), thick=36, height=130, style='metal', arches=[])),
    ('box', dict(name='pump_e', points=[(880, -420), (1040, -440), (1060, -310), (900, -290)], height=150,
                 style='metal')),
    # обломки вокруг центра с юга
    ('wall', dict(name='ruin_cs1', a=(-360, -300), b=(-170, -370), thick=34, height=110, style='metal', arches=[])),
    ('box', dict(name='ruin_cs2', points=[(10, -330), (170, -350), (180, -290), (20, -270)], height=110,
                 style='metal')),

    # ---------------------------------------------------------------- центр
    # врата: две колонны и арка над маяком C (с востока и запада), проход под ней свободен
    ('pillar', dict(name='gate_pillar_w', x=-430, y=0, radius=58, height=300, style='stone')),
    ('pillar', dict(name='gate_pillar_e', x=190, y=0, radius=58, height=300, style='stone')),
    # укрытия между центром и лавой (разные по виду, одинаковые по площади)
    ('box', dict(name='rock_ne', points=[(700, 170), (860, 120), (900, 260), (760, 320)], height=120,
                 style='rock')),
    ('box', dict(name='rock_se', points=[(720, -150), (880, -260), (930, -150), (780, -50)], height=120,
                 style='rock')),
    ('box', dict(name='rock_w', points=[(-1600, 40), (-1480, -60), (-1400, 60), (-1520, 150)], height=110,
                 style='rock')),
]

# гигантский скелет демона: лежит на спине с запада на восток к западу от центра; голова на
# западе, кости - модель (make_inferno_skeleton.py), коллизия - коробки по основным частям
SKELETON = dict(origin=(-900, 0), angle=0, length=520)


def element(name):
    for kind, data in ELEMENTS:
        if data['name'] == name:
            return kind, data
    raise KeyError(name)


def wall_segments(data):
    """сплошные куски стены (доли длины) между арками: [(t0, t1)], и арки [(t, ширина, высота)]."""
    a, b = data['a'], data['b']
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    cuts = sorted((t - width / 2 / length, t + width / 2 / length, height) for t, width, height in data['arches'])
    pieces, start = [], 0.0
    for t0, t1, _ in cuts:
        pieces.append((start, t0))
        start = t1
    pieces.append((start, 1.0))
    return length, pieces, cuts


def rim_x(y):
    """x бровки провала на высоте y (ломаная RIM)."""
    for (x0, y0), (x1, y1) in zip(RIM, RIM[1:]):
        if min(y0, y1) <= y <= max(y0, y1) and y0 != y1:
            return x0 + (x1 - x0) * (y - y0) / (y1 - y0)
    return RIM[0][0] if y > 0 else RIM[-1][0]
