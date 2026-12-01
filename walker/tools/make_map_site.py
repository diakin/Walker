"""Карта WALKER «Стройка» (wk_site), чистовая (01.12.2026).

python3 walker/tools/make_map_site.py <данные игры> <папка компиляции .../quake*/basewalker>

Захват маяков (g_gametype 8) на поле 2000 x 2000, расстановка — как в черновике
(make_map_site_draft.py, проволочная модель 30.11.2026): синие появляются у северного края,
красные у южного, пять маяков — четыре у углов и один на крыше дома в центре. Дом недостроен:
бетонный каркас в восемь этажей, кирпичные стены с окнами (вверху всё реже), на крыше площадка
с маяком C и бетонные панели по краям, четыре лестницы (север, юг, оба торца) по 32 ступени,
из плиты перекрытия торчит арматура. Сквозь дом проходит башенный кран: решётчатая башня,
кабина, стрела над домом на восток, противовес на запад, на крюке висит бетонная панель. По полю
бетонные блоки, штабели блоков, бетонные трубы на подкладках, бетономешалки и экскаваторы.

Масштаб (01.12.2026): роботы ростом 65-75 единиц - около 15 м при 4,5 единицы на метр. Под них
дом разделён на восемь этажей по 3,5 м, ступени 0,9 м, кран и техника - в настоящих размерах.

Рельеф: утоптанная земля с колеями от колёс, щебёночные подъезды к дому, две пары отвалов
(песок и щебень), за границей поля забор из профнастила и пологие холмы с травой.

Всё общее (текстуры, рельеф, небо, тени, модели, шейдеры) — из make_map_islands.py,
make_props.py и make_map_beacons.py, как у «Больших Маяков». Баланс команд: всё, кроме крана,
расставлено парами с поворотом на 180° вокруг центра; рельеф поля симметризован тем же
поворотом; кран стоит на оси запад-восток.

Сборка: walker/tools/build_site.sh <q3map> <bspc>.
"""
import math, os, sys
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_map_beacons as mb          # подключает make_map_islands (sys.argv) и make_props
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
isl.PLAY_X = isl.PLAY_Y = mb.PLAY
isl.COARSE_CELL = 64            # отвалы радиусом 170-200: на сетке 128 их форма терялась
isl.CELL = 64

Z0 = mb.BASE_Z                  # уровень земли на поле (24): от него всё, что в черновике стояло на 0
PLAY, HALF = mb.PLAY, mb.HALF
COVER = 130                     # бетонный блок в полный рост (робот около 60)

# дом: ширина по x, глубина по y (как в черновике). С 01.12.2026 - восемь этажей по 16 единиц
# (3,5 м при 4,5 единицы на метр; роботы около 15 м), крыша там же, где была (128)
HOUSE_X = 270
HOUSE_Y = 170
FLOORS = 8
FLOOR = 16
ROOF = FLOORS * FLOOR
SLAB = 2                        # перекрытие 0,45 м
COLUMN = 1.2                    # половина колонны 0,5 м
BAY = 27                        # шаг колонн около 6 м
WINDOW_WIDTH = 6.5              # окно 1,45 × 1,55 м, два в пролёте
WINDOW_SILL = 4
WINDOW_TOP = 11
STEP_RISE = 4                   # ступень 0,9 м (было 16 - 3,5 м); 32 ступени до крыши
STEP_RUN = 6
STAIR_STEPS = ROOF // STEP_RISE
STAIR_RUN = STAIR_STEPS * STEP_RUN          # 192
STAIR_WIDE = 128                # половина ширины лестниц с севера и юга
STAIR_END = 100                 # половина ширины лестниц с торцов
PANEL_HEIGHT = 96
CRANE_X = -200
# кран в настоящих пропорциях (01.12.2026): башня 2,2 м, высота 64 м, стрела 66 м, консоль 20 м
CRANE_HALF = 5
CRANE_TOP = 290
CRANE_JIB = 300
CRANE_COUNTER = 90
CRANE_HOOK_X = 40
CRANE_HOLE = CRANE_HALF + 3      # проём в перекрытиях под башню (уже робота: в шахту не провалиться)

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
        # ступени: тот же бетон под другим именем, без скругления рёбер (BEVEL_SHADERS): с
        # фасками на кромках ступеней боты не находили путь на крышу
        'step': isl.TEXTURES['concrete'],
        'step_dark': isl.TEXTURES['concrete_dark'],
    })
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
    """поле почти ровное (волны ±6), отвалы; под домом с лестницами, маяками и зонами
    появления ровно; за границей холмы. Поле симметрично поворотом на 180°."""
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
    # симметрия поворотом на 180°: сетка симметрична, поворот — переворот обеих осей
    height = 0.5 * (height + height[::-1, ::-1])
    outside = np.maximum(np.abs(grid_x), np.abs(grid_y)) - PLAY
    rise = np.clip((outside - 110) / (HALF - PLAY - 160), 0, 1)
    hills = isl.fft_noise(0, 1.6, 723, (shape[0] * 2, shape[1] * 2))[:shape[0], :shape[1]]
    height += (220 + 70 * hills) * rise * rise * (3 - 2 * rise)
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
    color *= (0.93 + 0.07 * isl.normalize(gaussian_filter(jitter, 3)))[..., None]
    return isl.to_image(color)


isl.make_colormap = site_colormap


# ================================================================ дом

def box(x0, y0, z0, x1, y1, z1, side, top=None, bottom=isl.CAULK):
    isl.add_box(x0, y0, Z0 + z0, x1, y1, Z0 + z1, side, top, bottom)


def house():
    """недостроенный дом в восемь этажей (01.12.2026): фундаментная плита, сетка колонн с шагом
    около 6 м, перекрытия через 16 единиц (с проёмом под башню крана), кирпичные стены с двумя
    окнами в пролёте. Нижние пять этажей почти все в кладке, шестой и седьмой - наполовину,
    восьмой - голый каркас. За лестницами стен нет: их не видно. Бетонные панели по краям
    площадки, лестницы. Все решения о кладке симметричны повороту на 180° (баланс команд)."""
    box(-HOUSE_X - 16, -HOUSE_Y - 16, -16, HOUSE_X + 16, HOUSE_Y + 16, 6, 'concrete_dark', 'concrete')
    FOOTPRINTS.append(([(-HOUSE_X, -HOUSE_Y), (HOUSE_X, -HOUSE_Y), (HOUSE_X, HOUSE_Y), (-HOUSE_X, HOUSE_Y)], (178, 176, 168)))
    columns_x = np.linspace(-HOUSE_X + 2, HOUSE_X - 2, int(round(2 * HOUSE_X / BAY)) + 1)
    columns_y = np.linspace(-HOUSE_Y + 2, HOUSE_Y - 2, int(round(2 * HOUSE_Y / BAY)) + 1)
    for x in columns_x:
        for y in columns_y:
            if abs(x - CRANE_X) < CRANE_HOLE + COLUMN and abs(y) < CRANE_HOLE + COLUMN:
                continue
            box(x - COLUMN, y - COLUMN, 6, x + COLUMN, y + COLUMN, ROOF - SLAB, 'concrete')
    hole = CRANE_HOLE
    for floor_index in range(1, FLOORS + 1):
        z_top = floor_index * FLOOR
        for x0, y0, x1, y1 in ((-HOUSE_X, -HOUSE_Y, CRANE_X - hole, HOUSE_Y), (CRANE_X + hole, -HOUSE_Y, HOUSE_X, HOUSE_Y),
                               (CRANE_X - hole, -HOUSE_Y, CRANE_X + hole, -hole), (CRANE_X - hole, hole, CRANE_X + hole, HOUSE_Y)):
            box(x0, y0, z_top - SLAB, x1, y1, z_top, 'concrete_dark', 'concrete', 'concrete_dark')

    def bricked(floor_index, key):
        """есть ли кладка в пролёте: внизу почти везде, выше реже, на верхнем этаже нет"""
        share = (0.88, 0.88, 0.88, 0.88, 0.85, 0.55, 0.45, 0.0)[floor_index]
        return ((key * 37 + floor_index * 11) % 100) / 100.0 < share

    def wall(floor_index, start, end, fixed, along_x, side, key):
        """стена пролёта: под окнами, над окнами и простенки между двумя окнами"""
        if not bricked(floor_index, key):
            return
        z_floor = 6 if floor_index == 0 else floor_index * FLOOR
        z_ceiling = (floor_index + 1) * FLOOR - SLAB
        sill, top = z_floor + (2 if floor_index == 0 else WINDOW_SILL), floor_index * FLOOR + WINDOW_TOP
        span = end - start
        windows = [(start + span * share - WINDOW_WIDTH / 2, start + span * share + WINDOW_WIDTH / 2) for share in (0.27, 0.73)]
        pieces = [(start, end, z_floor, sill), (start, end, top, z_ceiling),
                  (start, windows[0][0], sill, top), (windows[0][1], windows[1][0], sill, top), (windows[1][1], end, sill, top)]
        for a, b, z0, z1 in pieces:
            if b - a < 0.5 or z1 - z0 < 0.5:
                continue
            if along_x:
                box(a, fixed - 0.6, z0, b, fixed + 0.6, z1, 'brick')
            else:
                box(fixed - 0.6, a, z0, fixed + 0.6, b, z1, 'brick')

    count_x, count_y = len(columns_x) - 1, len(columns_y) - 1
    for floor_index in range(FLOORS):
        for side in (1, -1):
            for bay in range(count_x):
                x0, x1 = columns_x[bay] + COLUMN, columns_x[bay + 1] - COLUMN
                if x1 > -STAIR_WIDE - 16 and x0 < STAIR_WIDE + 16:
                    continue                    # за лестницей с севера и юга
                key = bay if side > 0 else count_x - 1 - bay
                wall(floor_index, x0, x1, side * (HOUSE_Y - 2), True, side, key)
            for bay in range(count_y):
                y0, y1 = columns_y[bay] + COLUMN, columns_y[bay + 1] - COLUMN
                if y1 > -STAIR_END - 16 and y0 < STAIR_END + 16:
                    continue                    # за лестницей с торца
                key = 100 + (bay if side > 0 else count_y - 1 - bay)
                wall(floor_index, y0, y1, side * (HOUSE_X - 2), False, side, key)
    # внутрь дома роботы не заходят: невидимая стенка (выстрелы проходят)
    box(-HOUSE_X + 2, -HOUSE_Y + 2, 6, HOUSE_X - 2, HOUSE_Y - 2, ROOF - SLAB, 'common/clip', 'common/clip', 'common/clip')
    # бетонные панели по краям площадки (между лестницами)
    panels = []
    for side in (1, -1):
        y = side * (HOUSE_Y - 8)
        for x0, x1 in ((-HOUSE_X, -STAIR_WIDE - 16), (STAIR_WIDE + 16, HOUSE_X)):
            for start in np.arange(x0, x1 - 1, 48):
                end = min(start + 46, x1)
                box(start, y - 7, ROOF, end, y + 7, ROOF + PANEL_HEIGHT, 'concrete_panel')
                panels.append((start, end, y))
    stairs()
    lifting_loops(panels)


def stringer(x0, x1, y_near, y_far, along_y):
    """бортик лестницы: призма с наклонным верхом от ROOF + 24 у дома до 24 у земли"""
    if along_y:
        polygon = [(x0, min(y_near, y_far)), (x1, min(y_near, y_far)), (x1, max(y_near, y_far)), (x0, max(y_near, y_far))]
        top = [(x0, y_near, Z0 + ROOF + 24), (x1, y_near, Z0 + ROOF + 24), (x0, y_far, Z0 + 24)]
    else:
        polygon = [(min(y_near, y_far), x0), (max(y_near, y_far), x0), (max(y_near, y_far), x1), (min(y_near, y_far), x1)]
        top = [(y_near, x0, Z0 + ROOF + 24), (y_near, x1, Z0 + ROOF + 24), (y_far, x0, Z0 + 24)]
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


def lifting_loops(panels):
    """монтажные петли на верхних торцах бетонных панелей (по две на панель) и арматура из
    торца перекрытия под верхним этажом: дом недостроен. Без столкновений."""
    mesh = props.Mesh()
    for x0, x1, y in panels:
        for x in (x0 + (x1 - x0) * 0.25, x0 + (x1 - x0) * 0.75):
            z = Z0 + ROOF + PANEL_HEIGHT
            props.beam(mesh, 'metal_rust', (x - 3, y, z - 1), (x - 3, y, z + 5), 1.1)
            props.beam(mesh, 'metal_rust', (x + 3, y, z - 1), (x + 3, y, z + 5), 1.1)
            props.beam(mesh, 'metal_rust', (x - 3.5, y, z + 5), (x + 3.5, y, z + 5), 1.1)
    # выпуски арматуры из торца перекрытия под голым верхним этажом по длинным сторонам (пары с
    # поворотом): стержни 25 мм длиной 0,5-1 м
    z_slab = Z0 + (FLOORS - 1) * FLOOR - 1
    for side in (1, -1):
        for x in np.arange(-HOUSE_X + 6, -STAIR_WIDE - 20, 4):
            sx = x if side > 0 else -x
            sy = side * HOUSE_Y
            length = 2.2 + (int(abs(x)) * 7) % 7 * 0.35
            props.beam(mesh, 'metal_rust', (sx, sy, z_slab), (sx, sy + side * length, z_slab - length * 0.15), 0.3)
    props.add_prop('site_rebar', mesh)


def beacon_c():
    """круг маяка C на крыше: плита на 3 единицы выше крыши, текстура beacon_c"""
    pad = isl.polygon_regular(0, 0, mb.BEACON_RADIUS, 24)
    scale = 2 * mb.BEACON_RADIUS / 228
    isl.add_prism(pad, Z0 + ROOF - 2, Z0 + ROOF + 3, 'beacon_c', 'hazard', isl.CAULK, True, None, (128, 128), scale)
    return Z0 + ROOF + 3


# ================================================================ кран

def crane():
    """башенный кран в настоящих пропорциях (01.12.2026; роботы около 15 м, 4,5 единицы на метр):
    решётчатая башня 2,2 м (10 единиц) высотой 64 м, поворотная часть с кабиной, стрела 66 м на
    восток над домом, противовесная консоль 20 м на запад с плитами противовеса, оголовок с
    тягами, тележка, канат и крюк с бетонной панелью над крышей. Модели (три части: MD3 до ±511
    единиц), столкновения - один брус по башне (робот шире её проёмов, между стойками не пройти).
    До 01.12.2026 кран был в 4-5 раз крупнее: башня 48, высота 560, стрела 720."""
    x0, y0, half = CRANE_X, 0, CRANE_HALF
    base, top = Z0 + 6, Z0 + CRANE_TOP
    corners = [(x0 - half, y0 - half), (x0 + half, y0 - half), (x0 + half, y0 + half), (x0 - half, y0 + half)]
    tower = props.Mesh()
    props.box(tower, 'concrete_dark', x0 - 12, y0 - 12, Z0 - 8, x0 + 12, y0 + 12, base)
    for corner_x, corner_y in corners:
        props.box(tower, 'crane_yellow', corner_x - 0.8, corner_y - 0.8, base, corner_x + 0.8, corner_y + 0.8, top)
    isl.add_box(x0 - half - 1, y0 - half - 1, Z0, x0 + half + 1, y0 + half + 1, top, 'clip_solid', 'clip_solid', 'clip_solid')
    # секции башни по 20 единиц (4,4 м): пояса и раскосы
    levels = list(range(base, top + 1, 20))
    if levels[-1] != top:
        levels.append(top)
    for z in levels[1:]:
        for index in range(4):
            props.beam(tower, 'crane_yellow', (*corners[index], z), (*corners[(index + 1) % 4], z), 0.9)
    for z_low, z_high in zip(levels, levels[1:]):
        for index in range(4):
            first, second = corners[index], corners[(index + 1) % 4]
            if index % 2 == 0:
                props.beam(tower, 'crane_yellow', (*first, z_low), (*second, z_high), 0.6)
            else:
                props.beam(tower, 'crane_yellow', (*second, z_low), (*first, z_high), 0.6)
    props.add_prop('crane_tower', tower)

    head = props.Mesh()
    jib_z = top + 8
    counter_end = x0 - CRANE_COUNTER
    # опорно-поворотное устройство и поворотная платформа
    props.cylinder(head, 'metal_dark', (x0, y0, top), (x0, y0, top + 2), 6.5, 16)
    props.box(head, 'crane_yellow', x0 - 6, y0 - 6, top + 2, x0 + 6, y0 + 6, jib_z, bottom=True)
    # кабина 2,4 × 2 × 2,5 м сбоку от башни: стёкла спереди и сбоку
    props.box(head, 'crane_yellow', x0 + 6, y0 + 2, top + 1, x0 + 17, y0 + 11, top + 12, bottom=True)
    props.box(head, 'glass_dark', x0 + 17, y0 + 3, top + 5, x0 + 17.3, y0 + 10, top + 11)
    props.box(head, 'glass_dark', x0 + 7.5, y0 + 11, top + 5, x0 + 15.5, y0 + 11.3, top + 11)
    # противовесная консоль с настилом, перилами и плитами противовеса
    props.box(head, 'crane_yellow', counter_end, -4, jib_z, x0 - 6, 4, jib_z + 2, bottom=True)
    props.railing(head, [(counter_end + 1, 4), (x0 - 6.5, 4)], jib_z + 2, 4.5, 8, 'crane_yellow')
    props.railing(head, [(x0 - 6.5, -4), (counter_end + 1, -4)], jib_z + 2, 4.5, 8, 'crane_yellow')
    for index in range(4):
        z = jib_z - 10 + index * 2.6
        props.box(head, 'concrete_dark', counter_end, -6, z, counter_end + 18, 6, z + 2.4, bottom=True)
    # оголовок (11 м над стрелой) и тяги
    apex = (x0, 0, jib_z + 50)
    for corner_x, corner_y in [(x0 - 5, -5), (x0 + 5, -5), (x0 + 5, 5), (x0 - 5, 5)]:
        props.beam(head, 'crane_yellow', (corner_x, corner_y, jib_z + 2), apex, 1.1)
    for z in (jib_z + 14, jib_z + 28):
        span = 5 * (1 - (z - jib_z - 2) / 48)
        for first, second in (((-1, -1), (1, -1)), ((1, -1), (1, 1)), ((1, 1), (-1, 1)), ((-1, 1), (-1, -1))):
            props.beam(head, 'crane_yellow', (x0 + first[0] * span, first[1] * span, z),
                       (x0 + second[0] * span, second[1] * span, z), 0.6)
    props.beam(head, 'metal_dark', apex, (x0 + 200, 0, jib_z + 7), 0.4)
    props.beam(head, 'metal_dark', apex, (counter_end + 4, 0, jib_z + 2), 0.4)
    props.cylinder(head, 'beacon_red', (x0, 0, jib_z + 50), (x0, 0, jib_z + 52), 0.9, 8)
    props.add_prop('crane_head', head)

    # стрела: треугольное сечение 8 × 8 (1,8 м), пояса и раскосы через 12 единиц
    jib = props.Mesh()
    jib_end = x0 + CRANE_JIB
    for y in (-4, 4):
        props.beam(jib, 'crane_yellow', (x0 + 6, y, jib_z + 1), (jib_end, y, jib_z + 1), 1.0)
    props.beam(jib, 'crane_yellow', (x0 + 6, 0, jib_z + 9), (jib_end - 4, 0, jib_z + 6), 1.0)
    for x in np.arange(x0 + 6, jib_end - 12, 12):
        height = jib_z + 9 - (x - x0 - 6) / (jib_end - 4 - x0 - 6) * 3
        for y in (-4, 4):
            props.beam(jib, 'crane_yellow', (x, y, jib_z + 1), (x + 6, 0, height), 0.6)
            props.beam(jib, 'crane_yellow', (x + 6, 0, height), (x + 12, y, jib_z + 1), 0.6)
        props.beam(jib, 'crane_yellow', (x, -4, jib_z + 1), (x, 4, jib_z + 1), 0.6)
    props.beam(jib, 'crane_yellow', (jib_end - 4, 0, jib_z + 6), (jib_end, -4, jib_z + 1), 0.8)
    props.beam(jib, 'crane_yellow', (jib_end - 4, 0, jib_z + 6), (jib_end, 4, jib_z + 1), 0.8)
    # тележка, канаты, крюковая обойма и панель 6,7 × 3 м на стропах над крышей
    hook_x = CRANE_HOOK_X
    props.box(jib, 'metal_dark', hook_x - 4, -5, jib_z - 2, hook_x + 4, 5, jib_z + 0.5, bottom=True)
    hook_top = Z0 + ROOF + 128
    for y in (-1, 1):
        props.beam(jib, 'metal_dark', (hook_x, y, jib_z - 2), (hook_x, y, hook_top + 3), 0.25)
    props.box(jib, 'crane_yellow', hook_x - 2, -1.5, hook_top, hook_x + 2, 1.5, hook_top + 3, bottom=True)
    props.cylinder(jib, 'metal_dark', (hook_x, 0, hook_top), (hook_x, 0, hook_top - 2), 0.5, 8)
    panel_top, panel_bottom = Z0 + ROOF + 114, Z0 + ROOF + 100
    for end in (-13, 13):
        props.beam(jib, 'metal_dark', (hook_x, 0, hook_top - 2), (hook_x + end, 0, panel_top), 0.2)
    props.box(jib, 'concrete_panel', hook_x - 15, -1.5, panel_bottom, hook_x + 15, 1.5, panel_top, bottom=True)
    props.add_prop('crane_jib', jib)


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


def concrete_tube(mesh, start, end, outer, inner, sides=16):
    """бетонная труба: наружная и внутренняя стенки, торцевые кольца"""
    props.cylinder(mesh, 'concrete', start, end, outer, sides, False)
    inside = props.Mesh()
    props.cylinder(inside, 'concrete_dark', start, end, inner, sides, False)
    positions, normals, faces = inside.arrays('concrete_dark')
    mesh.add('concrete_dark', positions, -normals, faces[:, ::-1])
    start, end = np.asarray(start, float), np.asarray(end, float)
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


def block_stack(name, x, y, angle, seed):
    """штабель блоков ступенькой: 3 внизу, 2 над ними"""
    origin = (x, y)
    ground = isl.ground_min(x - 130, y - 130, x + 130, y + 130) - 1
    for level, offsets in enumerate(((-74, 0, 74), (-37, 37))):
        for index, offset in enumerate(offsets):
            start = local(origin, angle, offset - 35, 0)
            end = local(origin, angle, offset + 35, 0)
            base = ground + level * 56
            mesh = props.concrete_block(start, end, base, 56, 110, seed + level * 10 + index, chips=4)
            props.add_lod_prop(f'{name}_{level}{index}', mesh, mesh.far)
    clip_rect(origin, angle, -109, -53, 109, 53, ground - 20, ground + 54, (128, 128, 124))
    clip_rect(origin, angle, -72, -53, 72, 53, ground + 54, ground + 110)


def concrete_row(name, x, y, angle, length, width, seed):
    """ряд бетонных блоков в полный рост вдоль оси angle"""
    x0, y0 = local((x, y), angle, -length / 2, 0)
    x1, y1 = local((x, y), angle, length / 2, 0)
    mb.blocks_along(name, x0, y0, x1, y1, width, seed)
    FOOTPRINTS.append(([local((x, y), angle, sx * length / 2, sy * width / 2) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))],
                       (128, 128, 124)))


def field():
    """предметы поля парами с поворотом на 180° (расстановка черновика)"""
    items = [
        (excavator, 'excavator', 170, 580, 200, ()),
        (block_stack, 'stack', -505, 600, 90, (2100,)),
        (concrete_row, 'row', -790, 270, 90, (250, 60, 2200)),
        (pipes, 'pipes', 808, 270, 90, ()),
        (mixer_truck, 'mixer', -640, -30, 0, ()),
    ]
    for function, name, x, y, angle, extra in items:
        function(f'{name}_n', x, y, angle, *extra)
        rx, ry = rotated(x, y)
        extra2 = tuple(value + 50 if isinstance(value, int) and value >= 2000 else value for value in extra)
        function(f'{name}_s', rx, ry, angle + 180, *extra2)


def fence():
    """забор из профнастила за границей поля (роботы к нему не подходят): листы 64 по ходу
    рельефа, столбы, по три модели на сторону"""
    distance = PLAY + 96
    height = 70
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


# ================================================================ расстановка и план

def layout():
    pads = {}
    for letter, x, y in mb.BEACONS:
        if letter == 'c':
            pads[letter] = (x, y, beacon_c())
        else:
            pads[letter] = (x, y, mb.beacon_pad(letter, x, y))
    house()
    crane()
    field()
    fence()
    return pads


def levelshot():
    """план сверху для меню: цветовая карта поля, дом, лестницы, предметы, маяки, появление"""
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
    draw.line([project(CRANE_X - CRANE_COUNTER, 0), project(CRANE_X + CRANE_JIB, 0)], fill=(206, 160, 38), width=3)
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
