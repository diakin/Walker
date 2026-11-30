"""Карта WALKER «Стройка» (wk_site), черновая модель (30.11.2026).

python3 walker/tools/make_map_site_draft.py <папка .../quake*/basewalker>

Захват маяков (g_gametype 8) на поле 2000 x 2000, как «Маяки» (wk_beacons): синие появляются
у северного края, красные у южного, пять маяков - четыре у углов и один в центре. В центре
недостроенный дом в два этажа (каркас: колонны, перекрытия, местами кладка), на крыше второго
этажа площадка с маяком C, по углам площадки бетонные панели. На площадку ведут четыре лестницы:
со стороны синих (север), со стороны красных (юг) и с обоих торцов. Сквозь дом проходит башенный
кран (решётчатая башня как у фермы на «Островах»): стрела над домом вдоль оси запад-восток.
По полю бетонные блоки, трубы, бетономешалки и экскаваторы.

Баланс команд: всё, кроме крана, расставлено парами с поворотом на 180 градусов вокруг центра
(как на «Маяках»): у каждой команды те же укрытия на тех же расстояниях от её появления и от
каждого маяка. Кран стоит на оси запад-восток (y = 0), на одинаковом расстоянии от обеих команд;
его башня решётчатая и пропускает выстрелы между стойками.

Вид - как у пробной карты wk_mechtest: однотонные светлые поверхности с тёмной линией по сетке
64 единицы, у каждого вида предметов свой цвет. Пишет maps/wk_site.map, textures/sitedraft/*.tga,
scripts/sitedraft.shader, shaderlist.txt, scripts/wk_site.arena, levelshots/wk_site.jpg (план
сверху). Дальше (walker/tools/build_site_draft.sh):

    q3map wk_site.map; q3map -vis wk_site.map; q3map -light -skylight 24 48 wk_site.map
    bspc -cfg walker/maps/aas_walker.cfg -bsp2aas wk_site.bsp      (навигация ботов)
"""
import math, os, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import ConvexHull

NAME = 'wk_site'
TITLE = 'Construction Site'
PLAY = 1000                 # половина поля: граница
WALL_HEIGHT = 160           # стенки по краю поля (в черновике вместо невидимой границы)
SKY_TOP = 1100
COVER = 130                 # бетонный блок в полный рост (робот около 90)

# дом: ширина по x, глубина по y, два этажа по 64
HOUSE_X = 270
HOUSE_Y = 170
FLOOR = 64
ROOF = 2 * FLOOR            # верх площадки второго этажа
SLAB = 10                   # толщина перекрытия
STEP_RISE = 16              # ступень ниже предела шага робота (STEPSIZE 18)
STEP_RUN = 24
STAIR_STEPS = ROOF // STEP_RISE
STAIR_RUN = STAIR_STEPS * STEP_RUN          # 192
STAIR_WIDE = 128            # половина ширины лестниц с севера и юга
STAIR_END = 100             # половина ширины лестниц с торцов
PANEL_HEIGHT = 96           # бетонные панели по углам площадки: робот за ними виден выше пояса
BEACON_C_RADIUS = 140       # площадка 340 в глубину

BEACONS = [('A', -760, 640), ('B', 760, 640), ('C', 0, 0), ('D', -760, -640), ('E', 760, -640)]
BEACON_RADIUS = 150
SPAWN_Y = 890
SPAWN_XS = [-340, -170, 0, 170, 340]
CRANE_X = -200              # башня крана в доме у западного края площадки (вне круга маяка C)

# цвет линии сетки по видам предметов (заливка - тот же оттенок, светлее)
SURFACES = {
    'ground': (120, 140, 110),
    'edge': (90, 110, 160),
    'concrete': (110, 110, 110),
    'slab': (150, 140, 120),
    'brick': (170, 90, 70),
    'stairs': (170, 130, 50),
    'panel': (120, 120, 150),
    'block': (95, 95, 95),
    'pipe': (80, 120, 140),
    'machine': (200, 160, 30),
    'crane': (220, 100, 30),
    'cab': (60, 70, 80),
}


def texture(colour, size=128, line=3):
    fill = tuple(int(255 - (255 - channel) * 0.22) for channel in colour)
    image = Image.new('RGB', (size, size), fill)
    ImageDraw.Draw(image).rectangle((0, 0, size - 1, size - 1), outline=colour, width=line)
    return image


# ================================================================ браши

class Brush:
    def __init__(self, material):
        self.material = material
        self.planes = []        # (три точки, материал)
        self.points = None      # углы для плана сверху

    def plane(self, normal, point, material=None):
        """плоскость с внешней нормалью normal через point (q3map: (p0 - p1) x (p2 - p1))"""
        normal = np.asarray(normal, float)
        normal = normal / np.linalg.norm(normal)
        helper = np.array([0.0, 0.0, 1.0]) if abs(normal[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        along_u = np.cross(helper, normal)
        along_u /= np.linalg.norm(along_u)
        along_v = np.cross(normal, along_u)
        point = np.asarray(point, float)
        self.planes.append(((point + along_u * 64, point, point + along_v * 64), material or self.material))

    def text(self):
        # всё, кроме пола, стенок по краю и неба, - detail (флаг содержимого 0x8000000): vis
        # делит карту только по ним, иначе на открытом поле с сотнями брашей он считает часами
        detail = 0 if self.material in STRUCTURAL else 134217728
        lines = ['{']
        for points, material in self.planes:
            coords = ' '.join('( ' + ' '.join(f'{value:.3f}'.rstrip('0').rstrip('.') for value in point) + ' )' for point in points)
            lines.append(f'{coords} sitedraft/{material} 0 0 0 0.5 0.5 {detail} 0 0')
        lines.append('}')
        return '\n'.join(lines)


BRUSHES = []
STRUCTURAL = ('ground', 'edge', 'sky')


def hull(material, points):
    """выпуклый браш по точкам (повёрнутые блоки, балки, цилиндры)"""
    points = np.asarray(points, float)
    shape = ConvexHull(points)
    brush = Brush(material)
    seen = []
    for equation in shape.equations:
        normal, offset = equation[:3], equation[3]
        key = np.round(np.append(normal, offset / 4), 3)
        if any(np.allclose(key, other, atol=2e-3) for other in seen):
            continue
        seen.append(key)
        brush.plane(normal, -offset * normal)
    brush.points = points
    BRUSHES.append(brush)


def box(material, low, high):
    x0, y0, z0 = low
    x1, y1, z1 = high
    hull(material, [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)])


def obox(material, center_x, center_y, length, width, z0, z1, angle=0.0):
    """блок, повёрнутый на angle градусов: length вдоль своей оси, width поперёк"""
    radians = math.radians(angle)
    along = np.array([math.cos(radians), math.sin(radians)])
    across = np.array([-along[1], along[0]])
    corners = []
    for sign_a in (-1, 1):
        for sign_b in (-1, 1):
            x, y = np.array([center_x, center_y]) + along * sign_a * length / 2 + across * sign_b * width / 2
            corners += [(x, y, z0), (x, y, z1)]
    hull(material, corners)


def beam(material, start, end, size):
    """балка квадратного сечения size от start до end"""
    start, end = np.asarray(start, float), np.asarray(end, float)
    axis = end - start
    axis /= np.linalg.norm(axis)
    helper = np.array([0.0, 0.0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    side = np.cross(axis, helper)
    side /= np.linalg.norm(side)
    up = np.cross(side, axis)
    corners = [point + side * a * size / 2 + up * b * size / 2 for point in (start, end) for a in (-1, 1) for b in (-1, 1)]
    hull(material, corners)


def cylinder(material, start, end, radius, sides=8):
    start, end = np.asarray(start, float), np.asarray(end, float)
    axis = end - start
    axis /= np.linalg.norm(axis)
    helper = np.array([0.0, 0.0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    side = np.cross(axis, helper)
    side /= np.linalg.norm(side)
    up = np.cross(side, axis)
    points = []
    for index in range(sides):
        angle = 2 * math.pi * (index + 0.5) / sides
        offset = side * math.cos(angle) * radius + up * math.sin(angle) * radius
        points += [start + offset, end + offset]
    hull(material, points)


def local(origin, angle, x, y):
    """точка (x, y) предмета, повёрнутого на angle и поставленного в origin"""
    radians = math.radians(angle)
    return (origin[0] + x * math.cos(radians) - y * math.sin(radians),
            origin[1] + x * math.sin(radians) + y * math.cos(radians))


def rotated(x, y, angle):
    """пара для другой команды: поворот на 180 градусов вокруг центра"""
    return -x, -y, angle + 180


# ================================================================ дом

def house():
    # фундаментная плита чуть шире дома
    box('concrete', (-HOUSE_X - 16, -HOUSE_Y - 16, 0), (HOUSE_X + 16, HOUSE_Y + 16, 6))
    # колонны каркаса по периметру и внутренний ряд
    columns_x = np.linspace(-HOUSE_X + 10, HOUSE_X - 10, 6)
    columns_y = np.linspace(-HOUSE_Y + 10, HOUSE_Y - 10, 4)
    for x in columns_x:
        for y in columns_y:
            if abs(x - CRANE_X) < 60 and abs(y) < 60:
                continue                # здесь башня крана
            box('concrete', (x - 10, y - 10, 6), (x + 10, y + 10, ROOF - SLAB))
    # перекрытия: первого этажа (с проёмом под башню крана) и площадка второго
    for z_top in (FLOOR, ROOF):
        box('slab', (-HOUSE_X, -HOUSE_Y, z_top - SLAB), (CRANE_X - 34, HOUSE_Y, z_top))
        box('slab', (CRANE_X + 34, -HOUSE_Y, z_top - SLAB), (HOUSE_X, HOUSE_Y, z_top))
        box('slab', (CRANE_X - 34, -HOUSE_Y, z_top - SLAB), (CRANE_X + 34, -34, z_top))
        box('slab', (CRANE_X - 34, 34, z_top - SLAB), (CRANE_X + 34, HOUSE_Y, z_top))
    # кладка местами: дом недостроен (на первом этаже больше, на втором меньше)
    span = columns_x[1] - columns_x[0]
    for floor_index, z0 in enumerate((6, FLOOR)):
        z1 = z0 + (FLOOR - SLAB - (0 if floor_index else 6)) * (1.0 if floor_index == 0 else 0.6)
        for side in (1, -1):
            # пролёты: одинаковые для севера и юга с поворотом (пролёт i на севере - пролёт 4 - i на юге)
            for index in ((0, 1, 3) if floor_index == 0 else (1, 4)):
                bay = index if side > 0 else 4 - index
                x0 = columns_x[bay] + 10
                x1 = x0 + span - 20
                y_wall = side * (HOUSE_Y - 10)
                box('brick', (x0, y_wall - 6, z0), (x1, y_wall + 6, z1))
        for side in (1, -1):
            x_wall = side * (HOUSE_X - 10)
            y_span = columns_y[1] - columns_y[0]
            for index in ((0, 2) if floor_index == 0 else (2,)):
                bay = index if side > 0 else 2 - index
                y0 = columns_y[bay] + 10
                box('brick', (x_wall - 6, y0, z0), (x_wall + 6, y0 + y_span - 20, z1))
    # внутрь дома роботы не заходят: прозрачная стенка по внутренней стороне колонн
    box('clip', (-HOUSE_X + 2, -HOUSE_Y + 2, 6), (HOUSE_X - 2, HOUSE_Y - 2, ROOF - SLAB))
    # бетонные панели по углам площадки (между лестницами)
    for side in (1, -1):
        y = side * (HOUSE_Y - 8)
        for x0, x1 in ((-HOUSE_X, -STAIR_WIDE - 16), (STAIR_WIDE + 16, HOUSE_X)):
            for start in np.arange(x0, x1 - 1, 48):
                end = min(start + 46, x1)
                box('panel', (start, y - 7, ROOF), (end, y + 7, ROOF + PANEL_HEIGHT))
    stairs()


def stairs():
    # с севера и юга: ступени по 16 х 24, ширина 256
    for side in (1, -1):
        for step in range(STAIR_STEPS):
            top = ROOF - step * STEP_RISE
            near = HOUSE_Y + step * STEP_RUN
            far = near + STEP_RUN
            y0, y1 = sorted((side * near, side * far))
            box('stairs', (-STAIR_WIDE, y0, 0), (STAIR_WIDE, y1, top))
        # бортики-косоуры по краям лестницы
        for x in (-STAIR_WIDE - 8, STAIR_WIDE + 8):
            hull('concrete', [(x - 8, side * HOUSE_Y, 0), (x + 8, side * HOUSE_Y, 0),
                              (x - 8, side * HOUSE_Y, ROOF + 24), (x + 8, side * HOUSE_Y, ROOF + 24),
                              (x - 8, side * (HOUSE_Y + STAIR_RUN), 0), (x + 8, side * (HOUSE_Y + STAIR_RUN), 0),
                              (x - 8, side * (HOUSE_Y + STAIR_RUN), 24), (x + 8, side * (HOUSE_Y + STAIR_RUN), 24)])
    # с торцов: ширина 200
    for side in (1, -1):
        for step in range(STAIR_STEPS):
            top = ROOF - step * STEP_RISE
            near = HOUSE_X + step * STEP_RUN
            far = near + STEP_RUN
            x0, x1 = sorted((side * near, side * far))
            box('stairs', (x0, -STAIR_END, 0), (x1, STAIR_END, top))
        for y in (-STAIR_END - 8, STAIR_END + 8):
            hull('concrete', [(side * HOUSE_X, y - 8, 0), (side * HOUSE_X, y + 8, 0),
                              (side * HOUSE_X, y - 8, ROOF + 24), (side * HOUSE_X, y + 8, ROOF + 24),
                              (side * (HOUSE_X + STAIR_RUN), y - 8, 0), (side * (HOUSE_X + STAIR_RUN), y + 8, 0),
                              (side * (HOUSE_X + STAIR_RUN), y - 8, 24), (side * (HOUSE_X + STAIR_RUN), y + 8, 24)])


# ================================================================ кран

def crane():
    """башенный кран по схеме фермы «Островов»: четыре стойки, пояса, раскосы; поворотная
    часть с кабиной, стрела над домом на восток, противовесная консоль на запад, оголовок с
    тягами. Канат и крюк над домом без столкновений (sitedraft/crane_rope)."""
    x0, y0 = CRANE_X, 0
    half = 24
    top = 560
    corners = [(x0 - half, y0 - half), (x0 + half, y0 - half), (x0 + half, y0 + half), (x0 - half, y0 + half)]
    box('concrete', (x0 - 40, y0 - 40, 0), (x0 + 40, y0 + 40, 8))
    for corner_x, corner_y in corners:
        box('crane', (corner_x - 4, corner_y - 4, 8), (corner_x + 4, corner_y + 4, top))
    levels = list(range(8, top + 1, 64))
    if levels[-1] != top:
        levels.append(top)
    for z in levels[1:]:
        for index in range(4):
            beam('crane', (*corners[index], z), (*corners[(index + 1) % 4], z), 5)
    for z_low, z_high in zip(levels, levels[1:]):
        for index in range(4):
            first, second = corners[index], corners[(index + 1) % 4]
            if index % 2 == 0:
                beam('crane', (*first, z_low), (*second, z_high), 3)
            else:
                beam('crane', (*second, z_low), (*first, z_high), 3)
    # поворотная часть и кабина
    box('crane', (x0 - 34, y0 - 34, top), (x0 + 34, y0 + 34, top + 30))
    box('cab', (x0 + 34, y0 + 14, top + 2), (x0 + 74, y0 + 46, top + 40))
    jib_z = top + 30
    jib_end = 520           # стрела до x = 520 (над домом и восточной лестницей)
    counter_end = x0 - 300
    # стрела: два нижних пояса и верхний, раскосы
    for y in (-14, 14):
        beam('crane', (x0 + 34, y, jib_z + 4), (jib_end, y, jib_z + 4), 5)
    beam('crane', (x0 + 34, 0, jib_z + 34), (jib_end - 20, 0, jib_z + 10), 5)
    for x in np.arange(x0 + 34, jib_end - 40, 48):
        height = jib_z + 34 - (x - x0 - 34) / (jib_end - 20 - x0 - 34) * 24
        for y in (-14, 14):
            beam('crane', (x, y, jib_z + 4), (x + 24, 0, height - 1), 3)
            beam('crane', (x + 24, 0, height - 1), (x + 48, y, jib_z + 4), 3)
    # противовесная консоль и противовес
    box('crane', (counter_end, -16, jib_z), (x0 - 34, 16, jib_z + 10))
    box('concrete', (counter_end, -26, jib_z - 34), (counter_end + 70, 26, jib_z + 18))
    # оголовок и тяги
    apex = (x0, 0, jib_z + 120)
    for corner_x, corner_y in [(x0 - 20, -20), (x0 + 20, -20), (x0 + 20, 20), (x0 - 20, 20)]:
        beam('crane', (corner_x, corner_y, jib_z + 30), apex, 5)
    beam('crane', apex, (x0 + 320, 0, jib_z + 28), 3)
    beam('crane', apex, (counter_end + 30, 0, jib_z + 10), 3)
    # тележка, канат и крюк с бетонной панелью над площадкой
    hook_x = 120
    box('cab', (hook_x - 16, -18, jib_z - 8), (hook_x + 16, 18, jib_z + 2))
    box('crane_rope', (hook_x - 1.5, -1.5, ROOF + 210), (hook_x + 1.5, 1.5, jib_z - 8))
    box('crane_rope', (hook_x - 8, -6, ROOF + 196), (hook_x + 8, 6, ROOF + 210))
    box('crane_rope', (hook_x - 60, -6, ROOF + 150), (hook_x + 60, 6, ROOF + 196))


# ================================================================ техника и материалы

def concrete_blocks(x, y, angle, length, width, height=COVER, piece=96):
    """ряд бетонных блоков вдоль оси angle"""
    count = max(1, int(round(length / piece)))
    each = length / count
    for index in range(count):
        center = local((x, y), angle, -length / 2 + each * (index + 0.5), 0)
        obox('block', center[0], center[1], each - 6, width, 0, height, angle)


def block_stack(x, y, angle):
    """штабель блоков ступенькой: 3 внизу, 2 над ними"""
    for index in range(3):
        center = local((x, y), angle, (index - 1) * 74, 0)
        obox('block', center[0], center[1], 70, 110, 0, 56, angle)
    for index in range(2):
        center = local((x, y), angle, (index - 0.5) * 74, 0)
        obox('block', center[0], center[1], 70, 110, 56, 112, angle)


def pipes(x, y, angle, length=170):
    """штабель труб: 3 внизу, 2 сверху, на подкладках"""
    radius = 20
    for index, (offset, level) in enumerate(((-42, 0), (0, 0), (42, 0), (-21, 1), (21, 1))):
        z = 8 + radius + level * radius * 1.75
        start = local((x, y), angle, -length / 2, offset)
        end = local((x, y), angle, length / 2, offset)
        cylinder('pipe', (start[0], start[1], z), (end[0], end[1], z), radius, 8)
    for along in (-length / 3, length / 3):
        center = local((x, y), angle, along, 0)
        obox('block', center[0], center[1], 16, 130, 0, 8, angle)


def mixer_truck(x, y, angle):
    """бетономешалка: рама, кабина, барабан наклонно, колёса"""
    obox('machine', *local((x, y), angle, 0, 0), 240, 64, 16, 32, angle)
    obox('cab', *local((x, y), angle, 95, 0), 50, 66, 32, 92, angle)
    start = local((x, y), angle, 50, 0)
    end = local((x, y), angle, -105, 0)
    cylinder('machine', (start[0], start[1], 64), (end[0], end[1], 88), 30, 8)
    for along in (90, -20, -80):
        for side in (-1, 1):
            center = local((x, y), angle, along, side * 36)
            obox('cab', center[0], center[1], 32, 12, 0, 32, angle)


def excavator(x, y, angle):
    """экскаватор: гусеницы, поворотная платформа, кабина, стрела с рукоятью и ковшом"""
    for side in (-1, 1):
        obox('cab', *local((x, y), angle, 0, side * 40), 150, 30, 0, 26, angle)
    obox('machine', *local((x, y), angle, -10, 0), 110, 96, 26, 62, angle)
    obox('cab', *local((x, y), angle, 30, 26), 40, 36, 62, 104, angle)
    boom_start = local((x, y), angle, 40, -12)
    boom_top = local((x, y), angle, 120, -12)
    stick_end = local((x, y), angle, 170, -12)
    beam('machine', (boom_start[0], boom_start[1], 60), (boom_top[0], boom_top[1], 150), 16)
    beam('machine', (boom_top[0], boom_top[1], 150), (stick_end[0], stick_end[1], 40), 12)
    bucket = local((x, y), angle, 176, -12)
    obox('machine', bucket[0], bucket[1], 30, 40, 0, 40, angle)


def field():
    """предметы поля парами с поворотом на 180 градусов (по черновику пользователя)"""
    items = [
        (excavator, 170, 580, 200),             # у северной лестницы, ковшом к дому
        (block_stack, -505, 600, 90),
        (concrete_blocks, -790, 270, 90, 250, 60),
        (pipes, 808, 270, 90),
        (mixer_truck, -640, -30, 0),
    ]
    for function, x, y, angle, *extra in items:
        function(x, y, angle, *extra)
        rx, ry, rangle = rotated(x, y, angle)
        function(rx, ry, rangle, *extra)


def edge():
    """пол и стенки по краю (в черновике вместо невидимой границы) и небо"""
    box('ground', (-PLAY - 64, -PLAY - 64, -32), (PLAY + 64, PLAY + 64, 0))
    box('edge', (-PLAY - 64, -PLAY - 64, 0), (-PLAY, PLAY + 64, WALL_HEIGHT))
    box('edge', (PLAY, -PLAY - 64, 0), (PLAY + 64, PLAY + 64, WALL_HEIGHT))
    box('edge', (-PLAY, -PLAY - 64, 0), (PLAY, -PLAY, WALL_HEIGHT))
    box('edge', (-PLAY, PLAY, 0), (PLAY, PLAY + 64, WALL_HEIGHT))
    big = PLAY + 128
    box('sky', (-big, -big, -64), (-PLAY - 64, big, SKY_TOP))
    box('sky', (PLAY + 64, -big, -64), (big, big, SKY_TOP))
    box('sky', (-PLAY - 64, -big, -64), (PLAY + 64, -PLAY - 64, SKY_TOP))
    box('sky', (-PLAY - 64, PLAY + 64, -64), (PLAY + 64, big, SKY_TOP))
    box('sky', (-big, -big, SKY_TOP), (big, big, SKY_TOP + 64))
    box('sky', (-big, -big, -128), (big, big, -64))


def beacon_pad(x, y, z, radius):
    points = []
    for index in range(24):
        angle = 2 * math.pi * (index + 0.5) / 24
        for height in (z, z + 3):
            points.append((x + radius * math.cos(angle), y + radius * math.sin(angle), height))
    hull('pad', points)


# ================================================================ вывод

def entities():
    lines = []

    def add(**keys):
        lines.append('{\n' + '\n'.join(f'"{key}" "{value}"' for key, value in keys.items()) + '\n}')

    for letter, x, y in BEACONS:
        z = ROOF if letter == 'C' else 0
        radius = BEACON_C_RADIUS if letter == 'C' else BEACON_RADIUS
        add(classname='team_beacon', origin=f'{x} {y} {z + 8}', radius=radius, letter=letter)
        add(classname='target_location', origin=f'{x} {y} {z + 48}', message=f'Beacon {letter}')
    for team, sign in (('blue', 1), ('red', -1)):
        for x in SPAWN_XS:
            angle = 270 if sign > 0 else 90
            origin = f'{x * sign} {SPAWN_Y * sign} 40'
            for classname in (f'team_CTF_{team}spawn', f'team_CTF_{team}player', 'info_player_deathmatch'):
                add(classname=classname, origin=origin, angle=angle)
    add(classname='info_player_intermission', origin='-900 -1100 520', angles='25 45 0')
    return '\n'.join(lines)


def levelshot(path):
    """план сверху: заливка по высоте верха браша, цвет по материалу"""
    size = 512
    image = Image.new('RGB', (size, size), SURFACES['ground'])
    draw = ImageDraw.Draw(image)
    scale = size / (2 * PLAY)
    order = sorted((brush for brush in BRUSHES if brush.points is not None and brush.material not in ('sky', 'ground', 'clip')),
                   key=lambda brush: brush.points[:, 2].max())
    for brush in order:
        flat = brush.points[:, :2]
        try:
            outline = flat[ConvexHull(flat).vertices]
        except Exception:
            continue
        colour = SURFACES.get(brush.material, (200, 200, 200))
        light = min(1.0, 0.55 + brush.points[:, 2].max() / 400)
        fill = tuple(int(255 - (255 - channel) * (1.1 - light)) for channel in colour)
        draw.polygon([((px + PLAY) * scale, (PLAY - py) * scale) for px, py in outline], fill=fill, outline=colour)
    for letter, x, y in BEACONS:
        radius = (BEACON_C_RADIUS if letter == 'C' else BEACON_RADIUS) * scale
        cx, cy = (x + PLAY) * scale, (PLAY - y) * scale
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(255, 255, 255), width=2)
        draw.text((cx - 4, cy - 6), letter, fill=(255, 255, 255))
    for sign, colour in ((1, (60, 110, 230)), (-1, (220, 60, 50))):
        for x in SPAWN_XS:
            cx, cy = (x * sign + PLAY) * scale, (PLAY - SPAWN_Y * sign) * scale
            draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=colour)
    image.save(path, quality=92)


def main():
    base = sys.argv[1]
    for folder in ('maps', 'textures/sitedraft', 'scripts', 'levelshots'):
        os.makedirs(os.path.join(base, folder), exist_ok=True)
    SURFACES['pad'] = (230, 230, 230)
    for name, colour in SURFACES.items():
        texture(colour).save(os.path.join(base, 'textures', 'sitedraft', f'{name}.tga'))
    texture(SURFACES['crane']).save(os.path.join(base, 'textures', 'sitedraft', 'crane_rope.tga'))
    Image.new('RGB', (64, 64), (176, 196, 214)).save(os.path.join(base, 'textures', 'sitedraft', 'sky.tga'))
    with open(os.path.join(base, 'scripts', 'sitedraft.shader'), 'w') as handle:
        handle.write('// WALKER map wk_site (draft), generated by walker/tools/make_map_site_draft.py\n\n'
                     'textures/sitedraft/sky\n{\n\tqer_editorimage textures/sitedraft/sky.tga\n'
                     '\tsurfaceparm sky\n\tsurfaceparm noimpact\n\tsurfaceparm nolightmap\n\tsurfaceparm nomarks\n'
                     '\tq3map_sun 1 0.96 0.88 230 40 55\n\tq3map_surfacelight 40\n\tskyparms - 512 -\n'
                     '\t{\n\t\tmap textures/sitedraft/sky.tga\n\t\trgbGen identity\n\t}\n}\n\n'
                     # невидимая стенка для роботов (внутрь дома); выстрелы проходят
                     'textures/sitedraft/clip\n{\n\tqer_trans 0.4\n\tsurfaceparm nodraw\n\tsurfaceparm nolightmap\n'
                     '\tsurfaceparm nonsolid\n\tsurfaceparm trans\n\tsurfaceparm nomarks\n\tsurfaceparm noimpact\n'
                     '\tsurfaceparm playerclip\n}\n\n'
                     # канат, крюк и груз крана: без столкновений
                     'textures/sitedraft/crane_rope\n{\n\tqer_editorimage textures/sitedraft/crane_rope.tga\n'
                     '\tsurfaceparm nonsolid\n\tsurfaceparm trans\n\t{\n\t\tmap $lightmap\n\t\trgbGen identity\n\t}\n'
                     '\t{\n\t\tmap textures/sitedraft/crane_rope.tga\n\t\tblendFunc GL_DST_COLOR GL_ZERO\n\t\trgbGen identity\n\t}\n}\n')
    with open(os.path.join(base, 'scripts', 'shaderlist.txt'), 'w') as handle:
        handle.write('sitedraft\n')
    with open(os.path.join(base, 'scripts', f'{NAME}.arena'), 'w') as handle:
        handle.write(f'{{\nmap "{NAME}"\nlongname "{TITLE}"\nfraglimit "0"\ntimelimit "10"\n'
                     'type "beacons team ffa"\nbots "Anvil Bastion Cinder Drake Ember"\n}\n')
    edge()
    house()
    crane()
    field()
    for letter, x, y in BEACONS:
        if letter != 'C':
            beacon_pad(x, y, 0, BEACON_RADIUS)
    with open(os.path.join(base, 'maps', f'{NAME}.map'), 'w') as handle:
        handle.write(f'{{\n"classname" "worldspawn"\n"message" "{TITLE}"\n"_minlight" "40"\n')
        handle.write('\n'.join(brush.text() for brush in BRUSHES))
        handle.write('\n}\n' + entities() + '\n')
    levelshot(os.path.join(base, 'levelshots', f'{NAME}.jpg'))
    print(f'{NAME}: {len(BRUSHES)} brushes')


if __name__ == '__main__':
    main()
