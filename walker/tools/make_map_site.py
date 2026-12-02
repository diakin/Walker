"""Карта WALKER «Стройка» (wk_site), чистовая (01.12.2026).

python3 walker/tools/make_map_site.py <данные игры> <папка компиляции .../quake*/basewalker>

Захват маяков (g_gametype 8) на поле 2000 x 2000, расстановка — как в черновике
(make_map_site_draft.py, проволочная модель 30.11.2026): синие появляются у северного края,
красные у южного, пять маяков — четыре у углов и один на верхней площадке постамента в центре.
Постамент под статую недостроен (01.12.2026: был жилой дом, но гигантские лестницы к дому были
нелогичны): бетонный массив высотой 28 м, четыре парадные лестницы по 32 ступени, местами
гранитная облицовка и карниз, строительные леса, на площадке штабели гранитных плит. Статуи
(02.12.2026, make_site_statue.py) - бронзовый теннисист перед подачей: четыре малые на углах
площадки постамента; гигант (вдвое больше прежней статуи) собирается: ноги стоят на площадке,
маяк C между ними, таз висит на крюке башенного крана, торс, голова и руки лежат на площадках
команд у маяков A и E. По полю штабели бетонных блоков в рост робота, бетонные трубы,
бетономешалки и экскаваторы. За металлическим забором - улицы, машины, поле и ЛЭП (деревьев и
домов нет с 02.12.2026); холмов и светящейся стены по краю поля нет, роботов останавливает забор.

Масштаб (01.12.2026): роботы ростом 65-75 единиц - около 15 м при 4,5 единицы на метр. Ступени
0,9 м, кран, техника и новостройки - в настоящих размерах.

Рельеф: утоптанная земля с колеями от колёс, щебёночные подъезды к дому, две пары отвалов
(песок и щебень), за границей поля забор из профнастила и пологие холмы с травой.

Всё общее (текстуры, рельеф, небо, тени, модели, шейдеры) — из make_map_islands.py,
make_props.py и make_map_beacons.py, как у «Больших Маяков». Баланс команд: всё, кроме крана,
расставлено парами с поворотом на 180° вокруг центра; рельеф поля симметризован тем же
поворотом; кран стоит на оси запад-восток.

Сборка: walker/tools/build_site.sh <q3map> <bspc>.
"""
import json, math, os, sys
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_map_beacons as mb          # подключает make_map_islands (sys.argv) и make_props
import make_site_statue as statue_model  # размеры, столкновения и стропы статуи
import make_site_surroundings as surroundings  # 02.12.2026: жилой район, поле и панорама за забором
isl = mb.isl
props = mb.props

mb.MAP = 'wk_site'
mb.TITLE = 'Construction Site'
mb.SHADER_FILE = 'walker_site'
mb.TERRAIN = 'terrain_site'
mb.COLORMAP = 'site_colormap'
mb.PLAY = 1000
mb.HALF = 1600
mb.BEACON_RADIUS = 150
mb.BEACONS = [('a', -760, 640), ('b', 760, 640), ('c', 0, 0), ('d', -760, -640), ('e', 760, -640)]
mb.SPAWN_Y = 890
mb.SPAWN_XS = [-340, -170, 0, 170, 340]
mb.INTERMISSION = ('-760 -980 430', '22 52 0')
mb.SPEAKERS = [(0, 0), (-700, 700), (700, -700)]

isl.MAP_NAME = mb.MAP
isl.TERRAIN_SHADER = mb.TERRAIN
isl.HALF_X = isl.HALF_Y = mb.HALF
# 01.12.2026: роботов останавливает забор (PLAY + 96), светящейся стены по краю поля нет
isl.PLAY_X = isl.PLAY_Y = mb.PLAY + 94
mb.BARRIER = 0
# 01.12.2026: меньше рассеянного света - тени темнее (рассеянный 7 и небо 15 вместо 10 и 24,
# build_site.sh). На экране тень на земле в карте освещения - (7 * 0,82 + 15) * 4 / 255 = 0,32 от
# освещённого (r_mapOverBrightBits 2 без аппаратной гаммы, освещённое упирается в 255; было 0,5),
# стена в тени - около 0,21; тени построек и роботов (стенсил) затемняют так же, 0,32 (было 0,6).
# Рельеф с шагом карты освещения 8: тень постамента резче
mb.AMBIENT = 7
mb.SUN_SHADOW = 0.32
mb.TERRAIN_SAMPLE = 8
isl.NO_SUN_LIGHT.add('pipe_inside')
isl.MODEL_LIGHT_FLOOR['pipe_inside'] = 0.22   # полумрак в трубах (02.12.2026)
isl.COARSE_CELL = 64            # отвалы радиусом 170-200: на сетке 128 их форма терялась
# фасады новостроек далеко за забором: крупная карта освещения
isl.LIGHTMAP_SAMPLE_SIZE.update({'facade_a': 32, 'facade_b': 32, 'facade_c': 32, 'tower_roof': 32, 'tower_wall': 32,
                                 'granite': 8})
# новостройки без столкновений: роботы до них не доходят (невидимые стены у забора), а сплошные
# башни ломали bspc - «entity reached from outside» при одной из башен, хотя оболочка цела
TOWER_SHADERS = ('facade_a', 'facade_b', 'facade_c', 'tower_roof', 'tower_wall') + surroundings.SHADERS
isl.SHADER_PARMS.update({name: ('surfaceparm nonsolid',) for name in TOWER_SHADERS})
# 02.12.2026: окрестности (make_site_surroundings.py) - своё небо с панорамой, тени деревьев
# запекает q3map, карта освещения улиц мельче фасадов
# 02.12.2026: без деревьев и многоэтажек за забором (улицы, машины, поле, ЛЭП остаются)
surroundings.TREES = surroundings.BUILDINGS = False
isl.SKY_SHADER = 'site_sky'
isl.make_sky = surroundings.make_sky
mb.EXTRA_SHADERS = surroundings.sky_shader()
isl.EXTRA_DEFINED.add('textures/walker/site_sky')
isl.BAKED_SUN_SHADOW.update({'leaves', 'leaves_dark', 'bark', 'pole', 'wire'})
isl.LIGHTMAP_SAMPLE_SIZE.update({'facade_d': 32, 'facade_e': 32, 'facade_f': 32, 'asphalt': 16, 'pavement': 16,
                                 'road_line': 16, 'road_dash_x': 16, 'road_dash_y': 16})
isl.CELL = 64

Z0 = mb.BASE_Z                  # уровень земли на поле (24): от него всё, что в черновике стояло на 0
PLAY, HALF = mb.PLAY, mb.HALF

# постамент (до 01.12.2026 - дом): ширина по x, глубина по y, верхняя площадка на 128 (28 м)
HOUSE_X = 270
HOUSE_Y = 170
ROOF = 128
CLADDING = 52                   # высота гранитной облицовки низа
SLAB_STACK = 48                 # штабели гранитных плит на площадке: укрытие ниже робота (около 70)
STEP_RISE = 4                   # ступень 0,9 м (было 16 - 3,5 м); 32 ступени до крыши
STEP_RUN = 6
STAIR_STEPS = ROOF // STEP_RISE
STAIR_RUN = STAIR_STEPS * STEP_RUN          # 192
STAIR_WIDE = 128                # половина ширины лестниц с севера и юга
STAIR_END = 100                 # половина ширины лестниц с торцов
STRINGER_RISE = 6               # бортик лестниц над линией ступеней (ниже шага робота 18 вместе со ступенью)
RAMP_SHOULDER = 1.5             # насыпи у лестниц: откос за углом постамента (подъём на единицу в сторону)
# статуи (02.12.2026): четыре малые на углах площадки постамента, гигант по частям - ноги у маяка
# C, таз на кране, торс, голова и руки на площадках команд. Модели и раскладка (столкновения
# срезами, низ, стропы таза) - make_site_statue.py, statue_layout.json; build_site.sh собирает их
# до карты
CORNER_ANGLES = {(-1, 1): 135, (1, 1): 45, (-1, -1): 225, (1, -1): 315}   # малые статуи лицом наружу
GIANT_DIRECTION = 32            # линия ступней гиганта (от правой к левой): на северо-восток, по диагонали площадки
PELVIS_LIFT = 40                # таз висит на кране над срезом ног
# площадки команд: середина, поворот, части (имя модели, место на площадке, поворот); один набор
# частей на две площадки, пара с поворотом на 180°
PLATFORMS = {'blue': ((-430, 655), 180, [('giant_torso', (-55, 35), 0), ('giant_arm_r', (5, -45), 0)]),
             'red': ((430, -655), 0, [('giant_head', (60, 35), 30), ('giant_arm_l', (-15, -40), 0)])}
PLATFORM_HALF = (110, 85)
PLATFORM_HEIGHT = 6             # ниже шага робота (18)
# кран (02.12.2026): к югу от постамента, стрела на север, крюк над тазом гиганта; выше прежнего
# (290 - 64 м): мог бы поставить на место и голову гиганта. Место по x, вылет крюка и длина стрелы -
# по тазу (statues)
CRANE_X, CRANE_Y = 0, -470
CRANE_HALF = 5
CRANE_TOP = 540
CRANE_COUNTER = 110
PELVIS = {}                     # таз на кране: origin, angle, base, top, slings (statues -> crane)
CRANE_LINE = []                 # стрела на плане сверху
BLOCK = (24, 12, 12)            # бетонный блок штабеля: 5,3 × 2,7 × 2,7 м

# отвалы на поле (x, y, радиус, высота, материал): каждый и его копия, повёрнутая на 180°
HEAPS = [(-480, 340, 190, 38, 'sand'), (330, 720, 170, 30, 'gravel')]
# подъезды: щебёнка и колеи (ломаные; каждая и её копия, повёрнутая на 180°)
PATHS = [[(-1080, -190), (-880, -120), (-700, -40), (-480, 0)],
         [(330, 1080), (270, 840), (200, 650), (110, 400)],
         [(-560, -1080), (-470, -800), (-430, -540), (-500, -260)]]

FOOTPRINTS = []                 # (многоугольник, цвет) для плана сверху

# постройки: тени рисует игра (q3map_nosunshadow), карта освещения мельче
isl.SHADOW_CASTER_SHADERS |= {'brick', 'concrete_panel', 'wood', 'step', 'step_dark'}
isl.LIGHTMAP_SAMPLE_SIZE.update({'brick': 8, 'concrete_panel': 8, 'step': 8, 'step_dark': 8})
props.TILE.update({'crane_yellow': 64, 'metal_dark': 64, 'glass_dark': 32, 'wood': 64, 'fence': 128})


def rotated(x, y):
    return -x, -y


def local(origin, angle, x, y):
    """точка (x, y) предмета, повёрнутого на angle градусов и поставленного в origin"""
    radians = math.radians(angle)
    return (origin[0] + x * math.cos(radians) - y * math.sin(radians),
            origin[1] + x * math.sin(radians) + y * math.cos(radians))


def axes(angle):
    radians = math.radians(angle)
    along = np.array([math.cos(radians), math.sin(radians), 0.0])
    return along, np.array([-along[1], along[0], 0.0]), np.array([0.0, 0.0, 1.0])


# ================================================================ текстуры

def tex_dirt(seed, tone=1.0):
    """утоптанная земля стройки: серо-бурая, мелкие камешки, трещинки высохшей корки."""
    size = isl.TEX
    large = isl.normalize(isl.fft_noise(size, 1.7, seed))
    fine = isl.fft_noise(size, 0.5, seed + 1)
    color = isl.colorize(0.7 * large + 0.3 * isl.normalize(isl.fft_noise(size, 1.1, seed + 2)),
                         [(0, (70, 62, 50)), (0.5, (98, 88, 72)), (1, (124, 112, 92))]) * tone
    f1, f2, cell = isl.worley(size, 40, seed + 3)
    local_rng = np.random.default_rng(seed + 4)
    count = cell.max() + 1
    radius = (size / 40) * (0.12 + 0.18 * local_rng.random(count))[cell]
    present = (local_rng.random(count) > 0.6)[cell]
    dome = np.sqrt(np.clip(1 - (f1 / radius) ** 2, 0, 1)) * present
    stone = local_rng.choice([0.8, 0.95, 1.1, 1.25], count)[cell]
    pebble = isl.soft(0.0, 0.3, dome)[..., None]
    color = color * (1 - pebble) + (color * stone[..., None] * isl.shade_relief(-dome * 4, 1.0)[..., None]) * pebble
    g1, g2, _ = isl.worley(size, 9, seed + 5)
    cracks = isl.soft(2.5, 0.5, g2 - g1) * isl.soft(0.5, 0.75, isl.normalize(isl.fft_noise(size, 1.3, seed + 6)))
    color *= (1 - 0.25 * cracks)[..., None]
    color *= (0.93 + 0.1 * fine)[..., None]
    return isl.to_image(color)


def tex_gravel(seed, base=(132, 130, 124)):
    """щебень: угловатые зёрна разных серых тонов со светотенью, тёмные промежутки."""
    size = isl.TEX
    f1, f2, cell = isl.worley(size, 64, seed, warp=(isl.fft_noise(size, 1.2, seed + 1) * 4, isl.fft_noise(size, 1.2, seed + 2) * 4))
    local_rng = np.random.default_rng(seed + 3)
    count = cell.max() + 1
    tone = local_rng.choice([0.62, 0.75, 0.86, 0.96, 1.08], count)[cell] * (0.95 + 0.1 * local_rng.random(count))[cell]
    edge = isl.soft(0.4, 3.0, f2 - f1)
    color = np.array(base, dtype=float)[None, None, :] * tone[..., None]
    color *= isl.shade_relief(edge * 5 + isl.fft_noise(size, 0.4, seed + 4), 1.0)[..., None] ** 0.8
    color *= (0.45 + 0.55 * edge)[..., None]
    return isl.to_image(color)


def tex_sand(seed):
    size = isl.TEX
    field = isl.normalize(isl.fft_noise(size, 1.5, seed))
    x = np.arange(size)[None, :] / size
    ripple = np.sin((x * 14 + field * 1.4) * 2 * np.pi)
    color = isl.colorize(np.clip(field * 0.85 + ripple * 0.05 + 0.08, 0, 1), [(0, (138, 118, 82)), (0.5, (166, 144, 102)), (1, (190, 168, 124))])
    color *= isl.shade_relief(ripple * 2 + field * 5, 0.6)[..., None]
    color *= (0.95 + 0.08 * isl.fft_noise(size, 0.3, seed + 1))[..., None]
    return isl.to_image(color)


def tex_brick(seed):
    """кирпичная кладка: 32 ряда на текстуру (128 единиц), перевязка со сдвигом в полкирпича,
    светлый раствор, кирпичи разных оттенков со сколами, потёки."""
    size = isl.TEX
    rows, per_row = 32, 10
    row_height = size / rows
    brick_length = size / per_row
    local_rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size].astype(float)
    row = (y // row_height).astype(int)
    shifted = x + (row % 2) * brick_length / 2
    column = (shifted // brick_length).astype(int) % per_row
    in_row = y - row * row_height
    in_brick = shifted % brick_length
    mortar = (in_row < 2.2) | (in_brick < 2.2)
    tones = local_rng.uniform(0.78, 1.12, (rows, per_row))
    hue = local_rng.uniform(-1, 1, (rows, per_row))
    tone = tones[row, column]
    shade = hue[row, column]
    color = np.stack([150 + 18 * shade, 72 + 8 * shade, 54 + 4 * shade], axis=-1) * tone[..., None]
    color *= (0.9 + 0.12 * isl.fft_noise(size, 0.2, seed + 1))[..., None]
    chips = isl.soft(0.8, 0.9, isl.normalize(isl.fft_noise(size, 0.6, seed + 2)))
    color = color * (1 - 0.35 * chips[..., None]) + np.array([120, 84, 70]) * 0.35 * chips[..., None]
    mortar_color = np.array([168, 162, 150]) * (0.9 + 0.12 * isl.normalize(isl.fft_noise(size, 0.5, seed + 3)))[..., None]
    color = np.where(mortar[..., None], mortar_color, color)
    streak = isl.normalize(isl.ndimage_blur(isl.fft_noise(size, 0.6, seed + 4), 1.0, 24))
    color *= (0.88 + 0.16 * streak)[..., None]
    return isl.to_image(color)


def tex_painted(seed, base, panel, rust, rivets=False, chips=0.12):
    """крашеный металл техники и крана: панели, швы, сколы краски до тёмного металла."""
    image = np.array(isl.tex_metal(seed, base, panel, rust, rivets)).astype(float)
    size = image.shape[0]
    chip_field = isl.normalize(isl.fft_noise(size, 0.7, seed + 7))
    amount = isl.soft(1 - chips, 1 - chips + 0.04, chip_field)[..., None]
    image = image * (1 - amount) + np.array([62, 60, 58]) * amount
    dirt = isl.normalize(isl.ndimage_blur(isl.fft_noise(size, 1.0, seed + 8), 1.0, 20))
    image *= (0.9 + 0.12 * dirt)[..., None]
    return isl.to_image(image)


def tex_rubber(seed):
    size = isl.TEX
    level = 36 + 6 * isl.fft_noise(size, 0.6, seed) + 4 * isl.fft_noise(size, 1.4, seed + 1)
    y = np.arange(size)[:, None]
    level = level * (0.85 + 0.15 * (np.sin(y / size * 2 * np.pi * 24) > 0))
    dust = isl.soft(0.6, 0.95, isl.normalize(isl.fft_noise(size, 1.5, seed + 2)))
    color = np.stack([level] * 3, axis=-1) * np.array([1.0, 0.98, 0.95])
    color = color * (1 - 0.35 * dust[..., None]) + np.array([96, 86, 70]) * 0.35 * dust[..., None]
    return isl.to_image(color)


def tex_glass(seed):
    size = isl.TEX
    y, x = np.mgrid[0:size, 0:size] / size
    streak = np.clip(np.sin((x + y * 0.6) * 2 * np.pi * 2.5) * 1.6 - 0.9, 0, 1)
    level = 0.35 + 0.25 * y + 0.4 * streak
    color = np.array([46, 64, 74])[None, None, :] * (1 + level[..., None]) + 6 * isl.fft_noise(size, 1.0, seed)[..., None]
    return isl.to_image(color)


def tex_wood(seed):
    """доски: вдоль x, по 8 на текстуру, волокна и сучки, потемнели от погоды."""
    size = isl.TEX
    y, x = np.mgrid[0:size, 0:size].astype(float)
    board = (y // (size / 8)).astype(int)
    local_rng = np.random.default_rng(seed)
    tone = local_rng.uniform(0.82, 1.1, 8)[board]
    grain = np.sin((y + isl.fft_noise(size, 1.4, seed + 1) * 14) * 0.9) * 0.5 + 0.5
    color = np.array([128, 98, 66])[None, None, :] * tone[..., None] * (0.86 + 0.18 * grain[..., None])
    gap = (y % (size / 8)) < 2.5
    color[gap] *= 0.45
    weather = isl.normalize(isl.fft_noise(size, 1.3, seed + 2))
    color = color * (1 - 0.3 * weather[..., None]) + np.array([118, 112, 100]) * 0.3 * weather[..., None]
    return isl.to_image(color)


def tex_granite(seed):
    """полированный гранит облицовки: тёмно-красно-серая масса с зёрнами полевого шпата и
    кварца, плиты по 128 × 64 с тонкими швами (текстура 512 = 128 единиц)."""
    size = isl.TEX
    local_rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size].astype(float)
    base = np.array([96.0, 70.0, 64.0])
    cloud = isl.normalize(isl.fft_noise(size, 1.2, seed))
    color = base[None, None, :] * (0.82 + 0.3 * cloud[..., None])
    grains = local_rng.random((size, size))
    color[grains > 0.93] = [170, 150, 140]
    color[grains < 0.06] = [36, 32, 34]
    from scipy.ndimage import gaussian_filter
    color = gaussian_filter(color, (0.6, 0.6, 0))
    joint = ((y % 256) < 2) | ((x % 512) < 2)
    color[joint] *= 0.55
    return isl.to_image(color)


def tex_facade(seed, style):
    """фасад новостройки, как на фотографии издали: текстура 512 = 128 единиц по ширине и
    высоте, 8 пролётов по 16 (3,6 м) и 8 этажей по 16. Окна с отражением неба (у каждого своя
    яркость, кое-где шторы и тёмные комнаты), белые рамы, межэтажные полосы, у стиля 'a' -
    оранжевые простенки, у 'b' - остеклённые лоджии через пролёт, у 'c' - сине-серые панели."""
    size = isl.TEX
    local_rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size].astype(float)
    walls = {'a': (222, 214, 196), 'b': (200, 196, 188), 'c': (150, 162, 176)}
    color = np.array(walls[style], dtype=float)[None, None, :] * (0.94 + 0.08 * isl.normalize(isl.fft_noise(size, 1.1, seed))[..., None])
    bay = 64
    floor = 64
    column = (x // bay).astype(int)
    row = (y // floor).astype(int)
    in_x = x % bay
    in_y = y % floor
    if style == 'a':
        accent = (column % 4) == 1
        color[accent] = color[accent] * 0.35 + np.array([214, 112, 46]) * 0.65
    if style == 'c':
        panel = ((column + row) % 3) == 0
        color[panel] *= 0.86
    # межэтажная полоса
    band = in_y > floor - 6
    color[band] *= 0.84
    # окна: 34 × 32 точек, низ на 16 от пола этажа
    window = (np.abs(in_x - bay / 2) < 17) & (in_y > floor - 6 - 16 - 32) & (in_y < floor - 6 - 16)
    if style == 'b':
        loggia = (column % 2) == 0
        window = window | (loggia & (np.abs(in_x - bay / 2) < 28) & (in_y > 6) & (in_y < floor - 8))
    tones = local_rng.uniform(0.75, 1.25, (size // floor, size // bay))
    kind = local_rng.random((size // floor, size // bay))
    sky = 1.0 - (in_y - (floor - 54)) / 40.0
    glass = np.stack([92 + 40 * sky, 118 + 44 * sky, 140 + 46 * sky], axis=-1) * tones[row, column][..., None]
    dark = kind[row, column] < 0.18
    glass[dark] *= 0.45
    curtain = (kind[row, column] > 0.86)
    glass[curtain] = glass[curtain] * 0.4 + np.array([196, 176, 140]) * 0.6
    color[window] = glass[window]
    # рамы: обвод и импост
    frame = window & ((np.abs(np.abs(in_x - bay / 2) - 16) < 1.5) | (np.abs(in_x - bay / 2) < 1.0)
                      | (np.abs(in_y - (floor - 22)) < 1.5) | (np.abs(in_y - (floor - 54)) < 1.5))
    color[frame] = [236, 236, 232]
    # тень под отливом и потёки
    sill_shadow = (np.abs(in_x - bay / 2) < 19) & (in_y > floor - 22) & (in_y < floor - 18)
    color[sill_shadow] *= 0.72
    streak = isl.normalize(isl.fft_noise(size, 1.6, seed + 5)) * np.clip((in_y - (floor - 18)) / 18, 0, 1)
    color *= (1 - 0.08 * streak[..., None])
    return isl.to_image(color)


SITE_TEXTURES = {}


def make_textures():
    original_make_textures()
    isl.TEXTURES['dirt'] = tex_dirt(301)
    isl.TEXTURES['dirt2'] = tex_dirt(302, 0.86)
    isl.TEXTURES['gravel'] = tex_gravel(303)
    isl.TEXTURES['sand'] = tex_sand(304)
    SITE_TEXTURES.update({
        'brick': tex_brick(311),
        'concrete_panel': isl.tex_concrete(312, 0.94, 256, 0.06),
        'crane_yellow': tex_painted(313, (206, 160, 38), 64, 0.08, True, 0.1),
        # 01.12.2026: краски и резина техники - в запечённых текстурах моделей make_site_machines.py
        'metal_dark': tex_painted(317, (62, 64, 66), 64, 0.18, True, 0.0),
        'glass_dark': tex_glass(319),
        'wood': tex_wood(320),
        'fence': isl.tex_container(321, (72, 112, 96)),
        # 01.12.2026: облицовка постамента и фасады новостроек за забором
        'granite': tex_granite(322),
        'facade_a': tex_facade(323, 'a'),
        'facade_b': tex_facade(324, 'b'),
        'facade_c': tex_facade(325, 'c'),
        'tower_roof': isl.TEXTURES['concrete'],
        'tower_wall': isl.TEXTURES['concrete_dark'],
        # внутренность бетонных труб: бетон без прямого солнца (NO_SUN_LIGHT), полумрак -
        # MODEL_LIGHT_FLOOR
        'pipe_inside': isl.TEXTURES['concrete'],
        # 02.12.2026: насыпи у лестниц постамента (ramps) - песок, как кучи на земле
        'embankment': isl.TEXTURES['sand'],
        # ступени: тот же бетон под другим именем, без скругления рёбер (BEVEL_SHADERS): с
        # фасками на кромках ступеней боты не находили путь на крышу
        'step': isl.TEXTURES['concrete'],
        'step_dark': isl.TEXTURES['concrete_dark'],
    })
    SITE_TEXTURES.update(surroundings.textures())
    for name, image in SITE_TEXTURES.items():
        isl.TEXTURES[name] = image
        isl.save_texture(f'textures/walker/{name}', image)


original_make_textures = isl.make_textures
isl.make_textures = make_textures


# ================================================================ рельеф

def heap_field(grid_x, grid_y):
    """высота отвалов (обе копии каждого)"""
    height = np.zeros_like(grid_x)
    for x, y, radius, top, _ in HEAPS:
        for cx, cy in ((x, y), rotated(x, y)):
            distance = np.hypot(grid_x - cx, grid_y - cy) / radius
            bump = np.clip(1 - distance ** 2, 0, 1) ** 1.6
            height = np.maximum(height, top * bump)
    return height


def coarse_height_map():
    """поле почти ровное (волны ±6), отвалы; под постаментом с лестницами, маяками и зонами
    появления ровно; за забором так же ровно (холмы убраны 01.12.2026). Поле симметрично
    поворотом на 180°."""
    step = isl.COARSE_CELL
    xs = np.arange(-HALF, HALF + 1, step, dtype=float)
    ys = np.arange(-HALF, HALF + 1, step, dtype=float)
    grid_x, grid_y = np.meshgrid(xs, ys)
    shape = grid_x.shape
    waves = isl.fft_noise(0, 2.0, 721, (shape[0] * 2, shape[1] * 2))[:shape[0], :shape[1]]
    bumps = isl.fft_noise(0, 1.3, 722, (shape[0] * 2, shape[1] * 2))[:shape[0], :shape[1]]
    height = Z0 + 6 * waves + 2 * bumps
    flats = [(x, y, mb.BEACON_RADIUS + 50, 140) for _, x, y in mb.BEACONS]
    flats += [(0, mb.SPAWN_Y, 420, 160), (0, -mb.SPAWN_Y, 420, 160)]
    for center_x, center_y, radius, falloff in flats:
        distance = np.hypot(grid_x - center_x, (grid_y - center_y) * (1.0 if radius < 300 else 2.2))
        weight = np.clip(1 - (distance - radius) / falloff, 0, 1)
        weight = weight * weight * (3 - 2 * weight)
        height = height * (1 - weight) + Z0 * weight
    # дом с лестницами: прямоугольник, ровно на Z0
    outside_house = np.hypot(np.maximum(np.abs(grid_x) - (HOUSE_X + STAIR_RUN + 48), 0),
                             np.maximum(np.abs(grid_y) - (HOUSE_Y + STAIR_RUN + 48), 0))
    weight = np.clip(1 - outside_house / 120, 0, 1)
    weight = weight * weight * (3 - 2 * weight)
    height = height * (1 - weight) + Z0 * weight
    height += heap_field(grid_x, grid_y)
    # 02.12.2026: за забором ровно (улицы, дома, поле - make_site_surroundings.py)
    outside = np.maximum(np.abs(grid_x), np.abs(grid_y)) - (PLAY + 60)
    weight = np.clip(outside / 60, 0, 1)
    height = height * (1 - weight) + Z0 * weight
    # симметрия поворотом на 180°: сетка симметрична, поворот — переворот обеих осей
    height = 0.5 * (height + height[::-1, ::-1])
    # 01.12.2026: холмов за забором нет - ровная земля до новостроек
    return xs, ys, height


isl.coarse_height_map = coarse_height_map


def polyline_distance(points, world_x, world_y):
    best = np.full(world_x.shape, np.inf)
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        dx, dy = bx - ax, by - ay
        fraction = np.clip(((world_x - ax) * dx + (world_y - ay) * dy) / (dx * dx + dy * dy), 0, 1)
        best = np.minimum(best, np.hypot(world_x - ax - fraction * dx, world_y - ay - fraction * dy))
    return best


def site_colormap():
    """цветовая карта рельефа: земля двух оттенков, щебень у дома и на подъездах, колеи,
    тёмные влажные пятна, песок и щебень на отвалах, трава за границей поля."""
    from scipy.ndimage import gaussian_filter
    size = isl.COLORMAP_SIZE
    span = 2 * HALF
    pixel_x = -HALF + (np.arange(size) + 0.5) * span / size
    pixel_y = HALF - (np.arange(size) + 0.5) * span / size
    world_x, world_y = np.meshgrid(pixel_x, pixel_y)
    footprint = span / size

    def noise(beta, seed):
        return isl.fft_noise(0, beta, seed, (size, size))

    variety = isl.normalize(noise(1.8, 731))
    patches = isl.normalize(noise(1.3, 732))
    jitter = noise(1.6, 733)
    dirt = isl.sample_tiled(isl.TEXTURES['dirt'], world_x, world_y, 256, footprint)
    dirt2 = isl.sample_tiled(isl.TEXTURES['dirt2'], world_x + 61, world_y - 37, 256, footprint)
    gravel = isl.sample_tiled(isl.TEXTURES['gravel'], world_x, world_y, 192, footprint)
    sand = isl.sample_tiled(isl.TEXTURES['sand'], world_x, world_y, 256, footprint)
    grass = isl.sample_tiled(isl.TEXTURES['grass'], world_x, world_y, 256, footprint)
    grass2 = isl.sample_tiled(isl.TEXTURES['grass2'], world_x + 97, world_y - 41, 256, footprint)

    def mix(base, other, weight):
        return base * (1 - weight[..., None]) + other * weight[..., None]

    color = mix(dirt, dirt2, isl.soft(0.4, 0.7, variety))
    # щебень вокруг дома и вдоль подъездов
    around_house = np.hypot(np.maximum(np.abs(world_x) - HOUSE_X - 20, 0), np.maximum(np.abs(world_y) - HOUSE_Y - 20, 0))
    stairs_ns = np.hypot(np.maximum(np.abs(world_x) - STAIR_WIDE - 40, 0), np.maximum(np.abs(world_y) - HOUSE_Y - STAIR_RUN - 50, 0))
    stairs_ew = np.hypot(np.maximum(np.abs(world_x) - HOUSE_X - STAIR_RUN - 50, 0), np.maximum(np.abs(world_y) - STAIR_END - 40, 0))
    gravel_weight = isl.soft(70 + 25 * jitter, 20, np.minimum(np.minimum(around_house, stairs_ns), stairs_ew))
    rut_weight = np.zeros_like(world_x)
    for path in PATHS:
        for points in (path, [rotated(x, y) for x, y in path]):
            distance = polyline_distance(points, world_x, world_y)
            gravel_weight = np.maximum(gravel_weight, 0.85 * isl.soft(46 + 14 * jitter, 26, distance))
            # две колеи по 7 единиц на расстоянии 18 от оси
            rut = isl.soft(5.5, 2.0, np.abs(distance - 18)) * isl.soft(0.25, 0.45, patches + 0.2)
            rut_weight = np.maximum(rut_weight, rut)
    color = mix(color, gravel, np.clip(gravel_weight, 0, 1))
    color = color * (1 - 0.38 * rut_weight[..., None]) + np.array([52, 44, 36]) * 0.38 * rut_weight[..., None]
    # влажные пятна и лужицы
    wet = isl.soft(0.82, 0.9, isl.normalize(noise(1.5, 734)))
    color *= (1 - 0.28 * wet)[..., None]
    # отвалы: песок и щебень по их кругу, с неровным краем
    for x, y, radius, top, material in HEAPS:
        other = sand if material == 'sand' else gravel * 1.05
        for cx, cy in ((x, y), rotated(x, y)):
            distance = np.hypot(world_x - cx, world_y - cy) / radius
            color = mix(color, other, isl.soft(1.08 + 0.08 * jitter, 0.85, distance))
    # пыль от бетона у дома (светлее)
    dust = isl.soft(120, 0, around_house) * 0.25
    color = color * (1 - dust[..., None]) + np.array([150, 146, 136]) * dust[..., None]
    # за забором трава
    outside = np.maximum(np.abs(world_x), np.abs(world_y)) - PLAY
    grass_color = mix(grass, grass2, isl.soft(0.4, 0.7, variety))
    color = mix(color, grass_color, isl.soft(70 + 30 * jitter, 160, outside))
    # 02.12.2026: на юге и западе (поле) грунтовая дорога вдоль забора, две колеи
    road_axis = surroundings.STREET - 10
    field_side = (world_y < -PLAY - 40) | (world_x < -PLAY - 40)
    to_road = np.minimum(np.where(world_y < 0, np.abs(-world_y - road_axis), 1e9), np.where(world_x < 0, np.abs(-world_x - road_axis), 1e9))
    track = isl.soft(20 + 4 * jitter, 6, to_road) * field_side
    color = mix(color, dirt2 * 0.95, track)
    ruts = isl.soft(3.0, 1.5, np.abs(to_road - 8)) * field_side
    color = color * (1 - 0.3 * ruts[..., None]) + np.array([60, 50, 40]) * 0.3 * ruts[..., None]
    color *= (0.93 + 0.07 * isl.normalize(gaussian_filter(jitter, 3)))[..., None]
    return isl.to_image(color)


isl.make_colormap = site_colormap


# ================================================================ дом

def box(x0, y0, z0, x1, y1, z1, side, top=None, bottom=isl.CAULK):
    isl.add_box(x0, y0, Z0 + z0, x1, y1, Z0 + z1, side, top, bottom)


def pedestal():
    """недостроенный постамент под статую (01.12.2026, вместо жилого дома): бетонный массив
    540 × 340 высотой 128 (28 м) с фундаментной плитой, четыре парадные лестницы. Не закончен:
    гранитная облицовка низа и гранитный карниз - только на части фасадов, у северо-западного и
    юго-восточного углов строительные леса, на площадке штабели
    гранитных плит (укрытия ниже робота). Всё, что влияет на игру, симметрично повороту на 180°."""
    box(-HOUSE_X - 16, -HOUSE_Y - 16, -16, HOUSE_X + 16, HOUSE_Y + 16, 6, 'concrete_dark', 'concrete')
    # массив: структурный браш (делит карту для видимости)
    # 02.12.2026: верх массива на Z0 + ROOF, как у лестниц и насыпей (был на ROOF - на 24 ниже: круг
    # маяка C висел над площадкой, лестницы выходили выше неё)
    isl.add_box(-HOUSE_X, -HOUSE_Y, -16, HOUSE_X, HOUSE_Y, Z0 + ROOF, 'concrete', 'concrete', isl.CAULK, detail=False)
    FOOTPRINTS.append(([(-HOUSE_X, -HOUSE_Y), (HOUSE_X, -HOUSE_Y), (HOUSE_X, HOUSE_Y), (-HOUSE_X, HOUSE_Y)], (178, 176, 168)))
    # открытые участки фасадов (между лестницами): (ось, знак, от, до)
    segments = []
    for side in (1, -1):
        for start, end in ((-HOUSE_X, -STAIR_WIDE - 16), (STAIR_WIDE + 16, HOUSE_X)):
            segments.append(('y', side, start, end))
        for start, end in ((-HOUSE_Y, -STAIR_END - 16), (STAIR_END + 16, HOUSE_Y)):
            segments.append(('x', side, start, end))

    def facade_box(axis, side, start, end, z0, z1, depth, shader):
        """плита на фасаде толщиной depth снаружи массива"""
        if axis == 'y':
            face = side * HOUSE_Y
            y0, y1 = sorted((face, face + side * depth))
            box(start, y0, z0, end, y1, z1, shader)
        else:
            face = side * HOUSE_X
            x0, x1 = sorted((face, face + side * depth))
            box(x0, start, z0, x1, end, z1, shader)

    for axis, side, start, end in segments:
        # пара с поворотом на 180°: (ось, знак, от, до) и (ось, -знак, -до, -от) - один класс
        kind = (axis, side * (1 if start < 0 else -1))
        # облицовка плитами по 32 со швом 1 до CLADDING: на двух классах уложена целиком, на
        # одном наполовину, на одном нет; гранитный карниз (выступ 3) - на двух классах
        height = {('y', 1): CLADDING, ('y', -1): CLADDING, ('x', 1): CLADDING // 2, ('x', -1): 0}[kind]
        position = start
        while height > 0 and position < end - 1:
            piece_end = min(position + 32, end)
            facade_box(axis, side, position, piece_end - 1, 6, 6 + height, 1.5, 'granite')
            position = piece_end
        if kind in (('y', 1), ('x', 1)):
            facade_box(axis, side, start, end, ROOF - 8, ROOF + 2, 3, 'granite')
    # анкерных болтов в центре нет (02.12.2026): там стоят ноги гиганта
    # штабели гранитных плит на площадке у длинных краёв (там, где у дома были бетонные панели)
    for side in (1, -1):
        for start, end in ((-HOUSE_X + 12, -STAIR_WIDE - 28), (STAIR_WIDE + 28, HOUSE_X - 12)):
            # один штабель посередине участка: по бокам проходы около 40 (робот 30 в ширину);
            # было два, щели 11-18, и к длинным краям площадки было не подойти (02.12.2026)
            # 02.12.2026: у лестницы, углы площадки - под малые статуи; на площадке, не над ней
            center = start + 20 if start > 0 else end - 20
            slab_stack(f'slabs_{side}_{int(center)}', center, side * (HOUSE_Y - 20), Z0 + ROOF,
                       int(center * side) % 97)
    scaffolding()
    stairs()
    ramps()


def slab_stack(name, x, y, base, seed):
    """штабель гранитных плит 40 × 16: восемь плит по 6, каждая чуть сдвинута; столкновение -
    сами браши"""
    local_rng = np.random.default_rng(seed + 900)
    z = base - Z0
    for layer in range(SLAB_STACK // 6):
        dx, dy = local_rng.uniform(-1.5, 1.5, 2)
        box(x - 20 + dx, y - 8 + dy, z, x + 20 + dx, y + 8 + dy, z + 6, 'granite')
        z += 6
    FOOTPRINTS.append(([(x - 20, y - 8), (x + 20, y - 8), (x + 20, y + 8), (x - 20, y + 8)], (110, 84, 78)))


def scaffolding():
    """строительные леса у двух углов постамента (северо-запад и юго-восток, пара с поворотом):
    стойки через 9 единиц (2 м), ярусы через 9, глубина 5, раскосы, настилы из досок на каждом
    втором ярусе. Без столкновений, кроме тонкой стенки по внешней стороне (роботы не проходят
    сквозь леса)."""
    mesh = props.Mesh()
    for sign in (1, -1):
        y_wall = sign * HOUSE_Y
        x_start, x_end = (-HOUSE_X + 4, -STAIR_WIDE - 24) if sign > 0 else (STAIR_WIDE + 24, HOUSE_X - 4)
        outer = y_wall + sign * 6
        inner = y_wall + sign * 1
        xs = np.arange(x_start, x_end + 0.1, 9)
        levels = np.arange(Z0 + 6, Z0 + ROOF + 1, 9)
        for x in xs:
            for y in (inner, outer):
                props.beam(mesh, 'metal_dark', (x, y, Z0 + 4), (x, y, Z0 + ROOF + 8), 0.35)
        for level_index, z in enumerate(levels):
            for y in (inner, outer):
                props.beam(mesh, 'metal_dark', (xs[0], y, z), (xs[-1], y, z), 0.3)
            for x in xs:
                props.beam(mesh, 'metal_dark', (x, inner, z), (x, outer, z), 0.3)
            if level_index % 2 == 1:
                props.box(mesh, 'wood', xs[0], min(inner, outer), z, xs[-1], max(inner, outer), z + 0.4, bottom=True)
        for index, x in enumerate(xs[:-1]):
            for z_low, z_high in zip(levels, levels[1:]):
                if (index + int(z_low)) % 2 == 0:
                    props.beam(mesh, 'metal_dark', (x, outer, z_low), (xs[index + 1], outer, z_high), 0.25)
        y0, y1 = sorted((outer, outer + sign * 1))
        isl.add_box(x_start, y0, Z0, x_end, y1, Z0 + ROOF, 'common/clip', 'common/clip', 'common/clip')
    props.add_prop('scaffolding', mesh)


def stringer(x0, x1, y_near, y_far, along_y):
    """бортик лестницы: призма с наклонным верхом на STRINGER_RISE выше линии ступеней (02.12.2026:
    было 24 - выше шага робота 18, с лестницы нельзя было сойти вбок и с площадки у её верха;
    теперь бортик перешагивается)"""
    high, low = Z0 + ROOF + STRINGER_RISE, Z0 + STRINGER_RISE
    if along_y:
        polygon = [(x0, min(y_near, y_far)), (x1, min(y_near, y_far)), (x1, max(y_near, y_far)), (x0, max(y_near, y_far))]
        top = [(x0, y_near, high), (x1, y_near, high), (x0, y_far, low)]
    else:
        polygon = [(min(y_near, y_far), x0), (max(y_near, y_far), x0), (max(y_near, y_far), x1), (min(y_near, y_far), x1)]
        top = [(y_near, x0, high), (y_near, x1, high), (y_far, x0, low)]
    isl.add_prism(polygon, Z0 - 16, None, 'concrete', 'concrete_dark', isl.CAULK, True, top)


def stairs():
    for side in (1, -1):
        for step in range(STAIR_STEPS):
            near = HOUSE_Y + step * STEP_RUN
            y0, y1 = sorted((side * near, side * (near + STEP_RUN)))
            box(-STAIR_WIDE, y0, -16, STAIR_WIDE, y1, ROOF - step * STEP_RISE, 'step_dark', 'step')
        for x in (-STAIR_WIDE - 8, STAIR_WIDE + 8):
            stringer(x - 8, x + 8, side * HOUSE_Y, side * (HOUSE_Y + STAIR_RUN), True)
        FOOTPRINTS.append(([(-STAIR_WIDE - 16, side * HOUSE_Y), (STAIR_WIDE + 16, side * HOUSE_Y),
                            (STAIR_WIDE + 16, side * (HOUSE_Y + STAIR_RUN)), (-STAIR_WIDE - 16, side * (HOUSE_Y + STAIR_RUN))], (160, 156, 148)))
    for side in (1, -1):
        for step in range(STAIR_STEPS):
            near = HOUSE_X + step * STEP_RUN
            x0, x1 = sorted((side * near, side * (near + STEP_RUN)))
            box(x0, -STAIR_END, -16, x1, STAIR_END, ROOF - step * STEP_RISE, 'step_dark', 'step')
        for y in (-STAIR_END - 8, STAIR_END + 8):
            stringer(y - 8, y + 8, side * HOUSE_X, side * (HOUSE_X + STAIR_RUN), False)
        FOOTPRINTS.append(([(side * HOUSE_X, -STAIR_END - 16), (side * (HOUSE_X + STAIR_RUN), -STAIR_END - 16),
                            (side * (HOUSE_X + STAIR_RUN), STAIR_END + 16), (side * HOUSE_X, STAIR_END + 16)], (160, 156, 148)))


def ramps():
    """земляные насыпи у лестниц (02.12.2026): на постамент можно подняться и спуститься не только
    по лестницам. Насыпь - у одного борта каждой лестницы, от её бортика до угла постамента: у
    стены вровень с площадкой, вниз с уклоном лестницы (4/6, 34°), поперёк ровная; за углом
    постамента - крутой откос (RAMP_SHOULDER, по нему не ходят). Поперёк ровная, потому что на
    скате с поперечным уклоном шаг проецируется на плоскость по нормали и робот, идущий прямо
    вверх, съезжает вбок (при уклоне 0,55 поперёк - на 16°, и робот сходил с насыпи за угол, не
    дойдя до верха). Вертушкой: северная - к востоку, восточная - к югу, южная - к западу,
    западная - к северу (пара с поворотом на 180°, мимо лесов у северо-западного и юго-восточного
    углов)."""
    reach = ROOF * STEP_RUN / STEP_RISE
    shoulder = ROOF / RAMP_SHOULDER
    # (ось лестницы, знак стены, знак сдвига вбок, край бортика, угол постамента)
    for axis, side, lateral, edge, corner in (('y', 1, 1, STAIR_WIDE + 16, HOUSE_X), ('y', -1, -1, STAIR_WIDE + 16, HOUSE_X),
                                              ('x', 1, -1, STAIR_END + 16, HOUSE_Y), ('x', -1, 1, STAIR_END + 16, HOUSE_Y)):
        face = HOUSE_Y if axis == 'y' else HOUSE_X
        width = corner - edge

        def world(across, out):
            first, second = lateral * (edge + across), side * (face + out)
            return (first, second) if axis == 'y' else (second, first)

        def prism(local, heights):
            polygon = [world(across, out) for across, out in local]
            area = sum(polygon[index][0] * polygon[(index + 1) % len(polygon)][1] - polygon[(index + 1) % len(polygon)][0] * polygon[index][1]
                       for index in range(len(polygon)))
            top = [world(*local[index]) + (Z0 + heights[index],) for index in range(3)]
            polygon = polygon if area > 0 else polygon[::-1]
            isl.add_prism(polygon, Z0 - 16, None, 'embankment', 'embankment', isl.CAULK, True, top)
            FOOTPRINTS.append((polygon, (176, 152, 108)))
        prism([(0, 0), (width, 0), (width, reach), (0, reach)], [ROOF, ROOF, 0])
        prism([(width, 0), (width + shoulder, 0), (width, reach)], [ROOF, 0, 0])


def beacon_c():
    """круг маяка C на площадке постамента: плита на 3 единицы выше её, текстура beacon_c"""
    pad = isl.polygon_regular(0, 0, mb.BEACON_RADIUS, 24)
    scale = 2 * mb.BEACON_RADIUS / 228
    isl.add_prism(pad, Z0 + ROOF - 2, Z0 + ROOF + 3, 'beacon_c', 'hazard', isl.CAULK, True, None, (128, 128), scale)
    return Z0 + ROOF + 3


# ================================================================ кран

def crane():
    """башенный кран (01.12.2026; 02.12.2026 - к югу от постамента, стрела на север, выше): решётчатая
    башня 2,2 м (10 единиц) высотой CRANE_TOP, поворотная часть с кабиной, стрела до крюка над
    тазом гиганта и ещё на 60, противовесная консоль с плитами противовеса, оголовок с тягами,
    тележка, канаты и крюк со стропами к тазу (кран ставит таз на ноги). Модели (три части: MD3
    до ±511 единиц от середины), столкновения - один брус по башне."""
    # 02.12.2026: стрела на север (+y), башня под линией крюка, крюк над серединой таза гиганта
    hook_x, hook_y = local(PELVIS['origin'], PELVIS['angle'], PELVIS['top'][0], PELVIS['top'][1])
    x0, y0, half = hook_x, CRANE_Y, CRANE_HALF
    ground = isl.ground_min(x0 - 14, y0 - 14, x0 + 14, y0 + 14)
    base, top = ground + 6, Z0 + CRANE_TOP

    def at(dx, dy, z):
        """точка в осях крана: dx - вдоль стрелы (на север), dy - вбок (на запад)"""
        return (x0 - dy, y0 + dx, z)

    def cbox(mesh, material, dx0, dy0, z0, dx1, dy1, z1, bottom=False):
        (xa, ya, _), (xb, yb, _) = at(dx0, dy0, 0), at(dx1, dy1, 0)
        props.box(mesh, material, min(xa, xb), min(ya, yb), z0, max(xa, xb), max(ya, yb), z1, bottom=bottom)

    corners = [(-half, -half), (half, -half), (half, half), (-half, half)]
    tower = props.Mesh()
    cbox(tower, 'concrete_dark', -12, -12, ground - 8, 12, 12, base)
    for cx, cy in corners:
        cbox(tower, 'crane_yellow', cx - 0.8, cy - 0.8, base, cx + 0.8, cy + 0.8, top)
    isl.add_box(x0 - half - 1, y0 - half - 1, ground - 8, x0 + half + 1, y0 + half + 1, top, 'clip_solid', 'clip_solid', 'clip_solid')
    props.caster([at(cx * 1.0, cy * 1.0, z) for cx, cy in corners for z in (base, top)])
    FOOTPRINTS.append(([(x0 - 12, y0 - 12), (x0 + 12, y0 - 12), (x0 + 12, y0 + 12), (x0 - 12, y0 + 12)], (206, 160, 38)))
    levels = list(np.arange(base, top + 0.1, 20))
    if levels[-1] < top - 0.1:
        levels.append(top)
    for z in levels[1:]:
        for index in range(4):
            props.beam(tower, 'crane_yellow', at(*corners[index], z), at(*corners[(index + 1) % 4], z), 0.9)
    for z_low, z_high in zip(levels, levels[1:]):
        for index in range(4):
            first, second = corners[index], corners[(index + 1) % 4]
            if index % 2 == 0:
                props.beam(tower, 'crane_yellow', at(*first, z_low), at(*second, z_high), 0.6)
            else:
                props.beam(tower, 'crane_yellow', at(*second, z_low), at(*first, z_high), 0.6)
    props.add_prop('crane_tower', tower)

    head = props.Mesh()
    jib_z = top + 8
    counter = -CRANE_COUNTER
    hook = hook_y - y0                      # вылет крюка
    length = hook + 60
    CRANE_LINE[:] = [at(counter, 0, 0)[:2], at(length, 0, 0)[:2]]
    props.cylinder(head, 'metal_dark', (x0, y0, top), (x0, y0, top + 2), 6.5, 16)
    cbox(head, 'crane_yellow', -6, -6, top + 2, 6, 6, jib_z, True)
    # кабина 2,4 × 2 × 2,5 м сбоку от башни, стёкла спереди и сбоку
    cbox(head, 'crane_yellow', 6, 2, top + 1, 17, 11, top + 12, True)
    cbox(head, 'glass_dark', 17, 3, top + 5, 17.3, 10, top + 11)
    cbox(head, 'glass_dark', 7.5, 11, top + 5, 15.5, 11.3, top + 11)
    # противовесная консоль: настил, перила, плиты противовеса
    cbox(head, 'crane_yellow', counter, -4, jib_z, -6, 4, jib_z + 2, True)
    props.railing(head, [at(counter + 1, 4, 0)[:2], at(-6.5, 4, 0)[:2]], jib_z + 2, 4.5, 8, 'crane_yellow')
    props.railing(head, [at(-6.5, -4, 0)[:2], at(counter + 1, -4, 0)[:2]], jib_z + 2, 4.5, 8, 'crane_yellow')
    for index in range(4):
        z = jib_z - 10 + index * 2.6
        cbox(head, 'concrete_dark', counter, -6, z, counter + 18, 6, z + 2.4, True)
    apex = at(0, 0, jib_z + 50)
    for cx, cy in ((-5, -5), (5, -5), (5, 5), (-5, 5)):
        props.beam(head, 'crane_yellow', at(cx, cy, jib_z + 2), apex, 1.1)
    for z in (jib_z + 14, jib_z + 28):
        span = 5 * (1 - (z - jib_z - 2) / 48)
        for first, second in (((-1, -1), (1, -1)), ((1, -1), (1, 1)), ((1, 1), (-1, 1)), ((-1, 1), (-1, -1))):
            props.beam(head, 'crane_yellow', at(first[0] * span, first[1] * span, z), at(second[0] * span, second[1] * span, z), 0.6)
    props.beam(head, 'metal_dark', apex, at(length * 0.66, 0, jib_z + 7), 0.4)
    props.beam(head, 'metal_dark', apex, at(counter + 4, 0, jib_z + 2), 0.4)
    props.cylinder(head, 'beacon_red', at(0, 0, jib_z + 50), at(0, 0, jib_z + 52), 0.9, 8)
    props.add_prop('crane_head', head)

    # стрела: треугольное сечение 8 × 8 (1,8 м), пояса и раскосы через 12
    jib = props.Mesh()
    for dy in (-4, 4):
        props.beam(jib, 'crane_yellow', at(6, dy, jib_z + 1), at(length, dy, jib_z + 1), 1.0)
    props.beam(jib, 'crane_yellow', at(6, 0, jib_z + 9), at(length - 4, 0, jib_z + 6), 1.0)
    for dx in np.arange(6, length - 12, 12):
        height = jib_z + 9 - (dx - 6) / (length - 10) * 3
        for dy in (-4, 4):
            props.beam(jib, 'crane_yellow', at(dx, dy, jib_z + 1), at(dx + 6, 0, height), 0.6)
            props.beam(jib, 'crane_yellow', at(dx + 6, 0, height), at(dx + 12, dy, jib_z + 1), 0.6)
        props.beam(jib, 'crane_yellow', at(dx, -4, jib_z + 1), at(dx, 4, jib_z + 1), 0.6)
    props.beam(jib, 'crane_yellow', at(length - 4, 0, jib_z + 6), at(length, -4, jib_z + 1), 0.8)
    props.beam(jib, 'crane_yellow', at(length - 4, 0, jib_z + 6), at(length, 4, jib_z + 1), 0.8)
    # тележка, канаты, крюковая обойма; стропы к тазу гиганта (02.12.2026)
    cbox(jib, 'metal_dark', hook - 4, -5, jib_z - 2, hook + 4, 5, jib_z + 0.5, True)
    hook_top = PELVIS['base'] + PELVIS['top'][2] + 45
    for dy in (-1, 1):
        props.beam(jib, 'metal_dark', at(hook, dy, jib_z - 2), at(hook, dy, hook_top + 3), 0.25)
    cbox(jib, 'crane_yellow', hook - 2, -1.5, hook_top, hook + 2, 1.5, hook_top + 3, True)
    props.cylinder(jib, 'metal_dark', at(hook, 0, hook_top), at(hook, 0, hook_top - 2), 0.5, 8)
    for sling_x, sling_y, sling_z in PELVIS['slings']:
        sx, sy = local(PELVIS['origin'], PELVIS['angle'], sling_x, sling_y)
        props.beam(jib, 'metal_dark', at(hook, 0, hook_top - 2), (sx, sy, PELVIS['base'] + sling_z), 0.5)
    props.add_prop('crane_jib', jib)


# ================================================================ статуи

def statue_layout():
    with open(os.path.join(isl.DATA, statue_model.FOLDER, 'statue_layout.json')) as handle:
        return json.load(handle)


def statue_entity(name, origin, angle, base):
    MACHINE_ENTITIES.append({'classname': 'misc_walker_model', 'model': f'{statue_model.FOLDER}/{name}.md3',
                             'origin': f'{origin[0]:.0f} {origin[1]:.0f} {base:.0f}', 'angle': f'{angle % 360:.0f}'})




def model_collision(entry, origin, angle, base, clip=True):
    """столкновения и тени модели по раскладке (единицы карты, оси модели): столкновения -
    кирпичики по слоям, тень - выпуклые оболочки тех же пятен слоя (02.12.2026; раньше -
    кирпичики, ужатые к середине: пила по краю тени на земле). Бронзу стенсил-тени не темнят
    (шейдер receiveNoShadows, renderer/tr_sunshadow.c), поэтому оболочки не ужимаются"""
    for x0, y0, x1, y1, z0, z1 in entry['collision']:
        if clip and (x1 - x0) * (y1 - y0) > 4:
            clip_rect(origin, angle, x0, y0, x1, y1, base + z0, base + z1)
    for points in entry['casters']:
        caster_points(origin, angle, base, points)


def lowest_boxes(entry, height=14):
    """прямоугольники нижнего слоя модели - для плана сверху"""
    low = entry['collision'][0][4] if entry['collision'] else 0
    return [box for box in entry['collision'] if box[4] < low + height]


def statues():
    """малые статуи на углах площадки постамента, ноги гиганта у маяка C, таз на кране (место -
    для крана), площадки команд с торсом, головой и руками (02.12.2026)"""
    layout = statue_layout()
    top = Z0 + ROOF
    small = layout['athlete']
    plate = [(x * small['scale'], y * small['scale']) for x, y in
             ((statue_model.BASE[0], statue_model.BASE[1]), (statue_model.BASE[3], statue_model.BASE[1]),
              (statue_model.BASE[3], statue_model.BASE[4]), (statue_model.BASE[0], statue_model.BASE[4]))]
    for (sign_x, sign_y), angle in CORNER_ANGLES.items():
        # плита целиком на площадке, в 4 от края
        turned = [local((0, 0), angle, x, y) for x, y in plate]
        origin = (sign_x * (HOUSE_X - 4 - max(sign_x * x for x, _ in turned)),
                  sign_y * (HOUSE_Y - 4 - max(sign_y * y for _, y in turned)))
        base = top - small['low']
        statue_entity('athlete', origin, angle, base)
        model_collision(small, origin, angle, base)
        FOOTPRINTS.append(([local(origin, angle, x, y) for x, y in plate], (150, 106, 62)))
    legs = layout['giant_legs']
    angle = GIANT_DIRECTION - math.degrees(math.atan2(legs['stance'][1], legs['stance'][0]))
    middle_x, middle_y = local((0, 0), angle, legs['ankle_middle'][0], legs['ankle_middle'][1])
    origin, base = (-middle_x, -middle_y), top + 1
    statue_entity('giant_legs', origin, angle, base)
    model_collision(legs, origin, angle, base)
    for x0, y0, x1, y1, _, _ in lowest_boxes(legs):
        FOOTPRINTS.append(([local(origin, angle, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))], (150, 106, 62)))
    pelvis = layout['giant_pelvis']
    statue_entity('giant_pelvis', origin, angle, base + PELVIS_LIFT)
    model_collision(pelvis, origin, angle, base + PELVIS_LIFT, clip=False)    # высоко над роботами: только тень
    PELVIS.update(origin=origin, angle=angle, base=base + PELVIS_LIFT, top=pelvis['top_centre'], slings=pelvis['slings'])
    for team, (centre, platform_angle, parts) in PLATFORMS.items():
        half_x, half_y = PLATFORM_HALF
        corners = [local(centre, platform_angle, x, y) for x, y in ((-half_x, -half_y), (half_x, -half_y), (half_x, half_y), (-half_x, half_y))]
        ground = isl.ground_min(min(x for x, _ in corners), min(y for _, y in corners), max(x for x, _ in corners), max(y for _, y in corners))
        isl.add_prism(corners, ground - 16, ground + PLATFORM_HEIGHT, 'concrete', 'concrete_dark')
        FOOTPRINTS.append((corners, (186, 184, 176)))
        surface = ground + PLATFORM_HEIGHT
        for name, (x, y), yaw in parts:
            entry = layout[name]
            place, part_angle = local(centre, platform_angle, x, y), platform_angle + yaw
            statue_entity(name, place, part_angle, surface - entry['low'])
            model_collision(entry, place, part_angle, surface - entry['low'])
            for x0, y0, x1, y1, _, _ in lowest_boxes(entry, 40):
                FOOTPRINTS.append(([local(place, part_angle, px, py) for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))],
                                   (150, 106, 62)))


# ================================================================ техника и материалы

def clip_rect(origin, angle, x0, y0, x1, y1, z0, z1, footprint=None, scale=1.0):
    """невидимый браш столкновений: прямоугольник предмета, повёрнутый на angle;
    scale - множитель координат предмета (техника, см. MIXER_SCALE)"""
    corners = [local(origin, angle, x * scale, y * scale) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    isl.add_prism(corners, z0, z1, 'clip_solid', 'clip_solid', 'clip_solid')
    if footprint:
        FOOTPRINTS.append((corners, footprint))


def obox(mesh, material, origin, angle, x, y, z0, z1, length, width, bottom=False):
    along, across, up = axes(angle)
    center = (*local(origin, angle, x, y), (z0 + z1) / 2)
    props.oriented_box(mesh, material, center, along, across, up, (length / 2, width / 2, (z1 - z0) / 2), bottom)


def point(origin, angle, x, y, z):
    return (*local(origin, angle, x, y), z)


# 01.12.2026: бетономешалки и экскаваторы - подробные модели make_site_machines.py (запекание
# bake_weapons.py), на карте сущности misc_walker_model: их рисует игра с бликом, рельефом и
# отражениями, стёкла кабин прозрачные. Здесь - место, тень и невидимые стенки столкновений.
MACHINE_ENTITIES = []
# Размер машин относительно роботов (01.12.2026): игра уменьшает модели при загрузке
# (RENDER_SCALE в make_site_machines.py, те же числа). Координаты ниже - в единицах модели,
# caster_* и clip_rect умножают их на масштаб. Стенки столкновений не ниже MACHINE_CLIP:
# выше шага робота (STEPSIZE 18), иначе роботы забирались бы на машины.
MIXER_SCALE = 0.155
EXCAVATOR_SCALE = 0.14
MACHINE_CLIP = 22


def machine_entity(model, origin, angle, ground):
    MACHINE_ENTITIES.append({'classname': 'misc_walker_model', 'model': f'models/sitemachines/{model}.md3',
                             'origin': f'{origin[0]:.0f} {origin[1]:.0f} {ground:.0f}', 'angle': f'{angle % 360:.0f}'})


def caster_box(origin, angle, ground, x0, y0, z0, x1, y1, z1, scale=1.0):
    """тень машины (общая система теней построек): брус в координатах машины"""
    props.caster([(*local(origin, angle, x * scale, y * scale), ground + z * scale)
                  for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)])


def caster_points(origin, angle, ground, points, scale=1.0):
    props.caster([(*local(origin, angle, x * scale, y * scale), ground + z * scale) for x, y, z in points])


def mixer_truck(name, x, y, angle):
    """бетономешалка (модель mixer.glb): рама, кабина, барабан, воронка, колёса"""
    origin = (x, y)
    scale = MIXER_SCALE
    reach = 140 * scale
    ground = isl.ground_min(x - reach, y - reach, x + reach, y + reach)
    machine_entity('mixer', origin, angle, ground)
    caster_box(origin, angle, ground, -138, -24, 18, 130, 24, 36, scale)
    caster_box(origin, angle, ground, 74, -37, 36, 126, 37, 108, scale)
    for wheel_x in (92, -52, -86):
        caster_box(origin, angle, ground, wheel_x - 15, -41, 2, wheel_x + 15, 41, 32, scale)
    front = np.array([58.0, 0.0, 60.0])
    rear = np.array([-118.0, 0.0, 92.0])
    ring = []
    for fraction, radius in ((0.0, 9), (0.1, 26), (0.33, 33.5), (0.5, 33), (0.75, 22), (1.0, 12)):
        centre = front + (rear - front) * fraction
        for step in range(12):
            angle_step = 2 * math.pi * step / 12
            ring.append((centre[0] - math.sin(angle_step) * radius * 0.17, centre[1] + math.cos(angle_step) * radius,
                         centre[2] + math.sin(angle_step) * radius))
    caster_points(origin, angle, ground, ring, scale)
    caster_box(origin, angle, ground, -146, -20, 96, -106, 20, 116, scale)
    clip_rect(origin, angle, -142, -40, 131, 40, ground - 8, ground + max(114 * scale, MACHINE_CLIP), (200, 110, 40), scale)


def excavator(name, x, y, angle):
    """экскаватор (модель excavator.glb): гусеницы, платформа, кабина, стрела, рукоять, ковш"""
    origin = (x, y)
    scale = EXCAVATOR_SCALE
    reach = 200 * scale
    ground = isl.ground_min(x - reach, y - reach, x + reach, y + reach)
    machine_entity('excavator', origin, angle, ground)
    for side in (-1, 1):
        caster_box(origin, angle, ground, -76, side * 32, 0, 76, side * 51, 28, scale)
    caster_box(origin, angle, ground, -76, -47, 30, 58, 47, 63, scale)
    caster_box(origin, angle, ground, 4, 8, 35, 46, 45, 101, scale)
    for first, second, half in (((36, 50), (70, 140), 9), ((70, 140), (120, 152), 8), ((104, 178), (150, 96), 6),
                                ((150, 96), (172, 40), 5)):
        caster_points(origin, angle, ground, [(px, py, pz + dz) for px, pz in (first, second) for py in (-20, -4)
                                              for dz in (-half, half)], scale)
    caster_box(origin, angle, ground, 164, -30, 0, 204, 7, 46, scale)
    clip_rect(origin, angle, -76, -56, 76, 56, ground - 8, ground + max(104 * scale, MACHINE_CLIP), (214, 168, 42), scale)
    clip_rect(origin, angle, 164, -32, 204, 8, ground - 8, ground + 46 * scale, None, scale)


def concrete_tube(mesh, start, end, outer, inner, sides=16, segments=10):
    """бетонная труба: наружная и внутренняя стенки, торцевые кольца. Внутренняя стенка - материал
    pipe_inside без прямого солнца, разбита по длине на segments колец: q3map освещает модели по
    вершинам, и свет неба у открытых концов плавно гаснет к середине трубы"""
    props.cylinder(mesh, 'concrete', start, end, outer, sides, False)
    start, end = np.asarray(start, float), np.asarray(end, float)
    props._caster_pause[0] += 1             # тень трубы - от наружной стенки, у внутренней своей нет
    for segment in range(segments):
        inside = props.Mesh()
        props.cylinder(inside, 'pipe_inside', start + (end - start) * segment / segments,
                       start + (end - start) * (segment + 1) / segments, inner, sides, False)
        positions, normals, faces = inside.arrays('pipe_inside')
        mesh.add('pipe_inside', positions, -normals, faces[:, ::-1])
    props._caster_pause[0] -= 1
    axis = (end - start) / np.linalg.norm(end - start)
    helper = np.array([0, 0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0, 0])
    side_u = np.cross(axis, helper); side_u /= np.linalg.norm(side_u)
    side_v = np.cross(axis, side_u)
    angles = np.linspace(0, 2 * math.pi, sides + 1)
    for center, sign in ((end, 1), (start, -1)):
        ring = [center + (math.cos(value) * side_u + math.sin(value) * side_v) * radius for radius in (outer, inner) for value in angles]
        faces = []
        for index in range(sides):
            a, b = index, index + 1
            c, d = sides + 1 + index + 1, sides + 1 + index
            faces += [(a, b, c), (a, c, d)] if sign > 0 else [(a, c, b), (a, d, c)]
        mesh.add('concrete', ring, [axis * sign] * len(ring), faces)


def pipes(name, x, y, angle, length=170):
    """штабель бетонных труб: 3 внизу, 2 сверху, на деревянных подкладках"""
    origin = (x, y)
    ground = isl.ground_min(x - 100, y - 100, x + 100, y + 100)
    radius = 20
    mesh = props.Mesh()
    for offset, level in ((-42, 0), (0, 0), (42, 0), (-21, 1), (21, 1)):
        z = ground + 8 + radius + level * radius * 1.75
        concrete_tube(mesh, point(origin, angle, -length / 2, offset, z), point(origin, angle, length / 2, offset, z), radius, radius - 4)
    for along in (-length / 3, length / 3):
        obox(mesh, 'wood', origin, angle, along, 0, ground - 2, ground + 8, 16, 136)
        for side in (-1, 1):
            obox(mesh, 'wood', origin, angle, along, side * 62, ground + 8, ground + 22, 12, 8)
    props.add_prop(name, mesh)
    clip_rect(origin, angle, -length / 2, -64, length / 2, 64, ground - 8, ground + 84, (150, 148, 140))


def block_pile(name, x, y, angle, length, width, layers, seed, stepped=True):
    """штабель бетонных блоков 24 × 12 × 12 (5,3 × 2,7 × 2,7 м) вместо гигантских блоков (01.12.2026):
    layers рядов, верхние ряды короче (ступенькой), блоки слегка сдвинуты. Одна модель на штабель
    (MD3, два уровня детализации), одна тень и стенки столкновений по рядам."""
    block_length, block_width, block_height = BLOCK
    local_rng = np.random.default_rng(seed)
    origin = (x, y)
    reach = max(length, width) / 2 + 8
    ground = isl.ground_min(x - reach, y - reach, x + reach, y + reach) - 1
    near, far = props.Mesh(), props.Mesh()
    along_count = max(1, int(round(length / block_length)))
    across_count = max(1, int(round(width / block_width)))
    props._caster_pause[0] += 1
    rows = []
    for layer in range(layers):
        shrink = layer // 2 if stepped else 0    # каждые два ряда на блок короче с каждой стороны
        count = along_count - 2 * shrink if layer < layers - 1 else max(1, along_count - 2 * shrink - 1)
        if count < 1:
            break
        first = -count * block_length / 2
        base = ground + layer * block_height
        for row in range(across_count):
            offset_y = (row - (across_count - 1) / 2) * block_width
            for index in range(count):
                start_x = first + index * block_length + local_rng.uniform(-0.8, 0.8)
                jitter = local_rng.uniform(-0.6, 0.6)
                start = local(origin, angle, start_x + 0.4, offset_y + jitter)
                end = local(origin, angle, start_x + block_length - 0.4, offset_y + jitter)
                mesh = props.concrete_block(start, end, base, block_height - 0.3, block_width - 0.6,
                                            seed * 31 + layer * 7 + row * 3 + index,
                                            chips=0)
                near.extend(mesh)
                far.extend(mesh.far)
        rows.append((first, -first, base, base + block_height))
    props._caster_pause[0] -= 1
    props.add_lod_prop(name, near, far)
    half_width = across_count * block_width / 2
    for x0, x1, z0, z1 in rows:
        clip_rect(origin, angle, x0 + 1, -half_width + 1, x1 - 1, half_width - 1, z0 - (20 if z0 <= ground else 0), z1 - 0.5)
        caster_box(origin, angle, 0, x0, -half_width, z0, x1, half_width, z1)
    FOOTPRINTS.append(([local(origin, angle, sx * along_count * block_length / 2, sy * half_width)
                        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (128, 128, 124)))


def block_row(name, x, y, angle, length, width, seed):
    """ряд из двух штабелей с проходом между ними (вместо ряда гигантских блоков)"""
    for index, offset in enumerate((-length / 4 - 10, length / 4 + 10)):
        cx, cy = local((x, y), angle, offset, 0)
        block_pile(f'{name}_{index}', cx, cy, angle, length / 2 - 24, width, 5, seed + index)


def field():
    """предметы поля: штабели блоков и трубы - парами с поворотом на 180°; экскаватор и
    бетономешалка (02.12.2026) - не парами: экскаватор, стоявший у маяка B, и бетономешалка у
    восточной лестницы поменялись местами"""
    items = [
        (block_row, 'row', -790, 270, 90, (250, 36, 2200)),
        (pipes, 'pipes', 808, 270, 90, ()),
    ]
    for function, name, x, y, angle, extra in items:
        function(f'{name}_n', x, y, angle, *extra)
        rx, ry = rotated(x, y)
        extra2 = tuple(value + 50 if isinstance(value, int) and value >= 2000 else value for value in extra)
        function(f'{name}_s', rx, ry, angle + 180, *extra2)
    excavator('excavator_s', -170, -580, 20)
    mixer_truck('mixer_n', -640, -30, 0)
    excavator('excavator_n', 640, 30, 160)
    mixer_truck('mixer_s', 170, 590, 200)


def fence():
    """забор из профнастила за границей поля (роботы к нему не подходят): листы 64 по ходу
    рельефа, столбы, по три модели на сторону. 03.12.2026: вчетверо ниже (было 70) - роботов
    останавливают невидимые стены common/clip у края игровой зоны (make_map_islands.py, PLAY_X
    = PLAY + 94, от низа карты почти до неба), а не забор"""
    distance = PLAY + 96
    height = 17.5
    for side_index, (axis_x, axis_y) in enumerate(((1, 0), (0, 1), (-1, 0), (0, -1))):
        normal = np.array([axis_y, -axis_x], dtype=float)         # наружу
        along = np.array([axis_x, axis_y], dtype=float)
        start = -normal * distance - along * distance
        total = 2 * distance
        chunk = total / 3
        for part in range(3):
            mesh = props.Mesh()
            for index in range(int(chunk // 64)):
                u0 = part * chunk + index * 64
                first = start + along * u0
                second = start + along * (u0 + 64)
                base = isl.ground_min(min(first[0], second[0]) - 2, min(first[1], second[1]) - 2,
                                      max(first[0], second[0]) + 2, max(first[1], second[1]) + 2) - 4
                inner = -normal * 1.0
                outer = normal * 1.0
                props.quad(mesh, 'fence', (*(first + inner), base), (*(second + inner), base), (*(second + inner), base + height),
                           (*(first + inner), base + height))
                props.quad(mesh, 'fence', (*(second + outer), base), (*(first + outer), base), (*(first + outer), base + height),
                           (*(second + outer), base + height))
                props.caster([(*(point + offset), z) for point in (first, second) for offset in (inner, outer)
                              for z in (base, base + height)])
                props.box(mesh, 'metal_dark', first[0] - 2, first[1] - 2, base, first[0] + 2, first[1] + 2, base + height + 4)
            props.add_prop(f'fence_{side_index}{part}', mesh)


# новостройки за забором (01.12.2026): (центр x, центр y, ширина по x, глубина по y, этажей, фасад);
# этаж 16 единиц (3,6 м), 18-25 этажей - 65-90 м; размеры и центры кратны 16 (пролёты фасада по 16)
# ================================================================ расстановка и план

def layout():
    pads = {}
    for letter, x, y in mb.BEACONS:
        if letter == 'c':
            pads[letter] = (x, y, beacon_c())
        else:
            pads[letter] = (x, y, mb.beacon_pad(letter, x, y))
    pedestal()
    statues()
    crane()
    field()
    fence()
    surroundings.build()
    return pads


def levelshot():
    """план сверху для меню: цветовая карта поля, постамент, лестницы, предметы, маяки, появление"""
    size = 512
    colormap = Image.open(os.path.join(isl.DATA, 'textures', 'walker', mb.COLORMAP + '.jpg')).convert('RGB')
    full = colormap.size[0]
    crop = int(full * PLAY / HALF)
    left = (full - crop) // 2
    image = colormap.crop((left, left, left + crop, left + crop)).resize((size, size), Image.LANCZOS)
    draw = ImageDraw.Draw(image)
    scale = size / (2 * PLAY)
    project = lambda px, py: ((px + PLAY) * scale, (PLAY - py) * scale)
    for polygon, color in FOOTPRINTS:
        draw.polygon([project(px, py) for px, py in polygon], fill=color, outline=tuple(int(value * 0.6) for value in color))
    draw.line([project(*CRANE_LINE[0]), project(*CRANE_LINE[1])], fill=(206, 160, 38), width=3)
    for _, x, y in mb.BEACONS:
        radius = mb.BEACON_RADIUS * scale
        cx, cy = project(x, y)
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(240, 240, 240), width=2)
    for sign, color in ((1, (60, 110, 230)), (-1, (220, 60, 50))):
        for x in mb.SPAWN_XS:
            cx, cy = project(x * sign, mb.SPAWN_Y * sign)
            draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=color)
    path = os.path.join(isl.DATA, 'levelshots', mb.MAP + '.jpg')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.save(path, quality=90)


mb.layout = layout
mb.levelshot = levelshot
original_write_props = props.write_props


def write_props(compile_dir):
    """модели построек и сущности техники (misc_walker_model) - в одном списке сущностей карты"""
    entities, rest = original_write_props(compile_dir)
    return entities + MACHINE_ENTITIES, rest


props.write_props = write_props

if __name__ == '__main__':
    mb.main()
