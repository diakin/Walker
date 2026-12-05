"""Карта WALKER «Золотые шпили» (wk_spires) для захвата маяков (g_gametype 8), 05.12.2026.

python3 walker/tools/make_map_spires.py <данные игры> <папка компиляции .../quake*/basewalker>

Золотой город свободных форм под фиолетовым небом. Поле 3400 x 3400 (680 м, чуть меньше
«Больших Маяков»), маяки как там: два у каждой команды (синие на севере — A и B, красные на
юге — D и E) и C в центре на круглой площадке, над которой парит большой кристалл.
Пол выложен плиткой с узором, рельеф — террасы высотой 48 с пандусами. Постройки: шпили,
стрельчатые арки и аркады, купола, пилоны с парящими кристаллами, парапеты
(make_spires_props.py). Расстановка не симметрична, баланс проверен числами
(spires_layout.py — план, spires_balance.py — проверка).

Край поля — фиолетовый светящийся туман (четыре объёма тумана от ±1700 до края карты). Робот,
зашедший в туман, растворяется в нём (туман движка: чем глубже, тем гуще) и гибнет: урон
растёт с глубиной (game/g_robots.c, ключ worldspawn "fogzone"), в глубине на ±2000 —
невидимая стена. Свет всей карты фиолетовый: солнце, свет неба (q3map -skycolor), рассеянный
свет и лампы вдоль тумана; кристаллы светятся голубым.

Всё общее (рельеф, тени построек, модели, запись карты) — из make_map_beacons.py и
make_map_islands.py. Сборка: walker/tools/build_spires.sh <q3map> <bspc>.
Переменная WALKER_NAV=1: копия для навигации ботов — невидимая стена по краю тумана, чтобы
боты не прокладывали пути через туман.
"""
import math, os, re, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_map_beacons as mb          # подключает make_map_islands (sys.argv) и make_props
import spires_layout as lay
import make_spires_props as sp
isl = mb.isl
props = mb.props

NAV = os.environ.get('WALKER_NAV') == '1'

mb.MAP = 'wk_spires'
mb.TITLE = 'Golden Spires'
mb.SHADER_FILE = 'walker_spires'
mb.TERRAIN = 'terrain_spires'
mb.COLORMAP = 'spires_colormap'
mb.PLAY = lay.PLAY
mb.HALF = lay.HALF
mb.BASE_Z = lay.BASE_Z
mb.BEACON_RADIUS = lay.BEACON_RADIUS
mb.BEACONS = [(letter, x, y) for letter, (x, y) in lay.BEACONS.items()]
mb.SPAWN_Y = lay.SPAWN_Y
mb.SPAWN_XS = lay.SPAWN_XS
mb.INTERMISSION = ('-1500 -1550 620', '20 50 0')   # 05.12.2026: было y -1750 — в тумане
mb.SPEAKERS = [(0, 0), (-1200, 1200), (1200, -1200), (-1200, -1200), (1200, 1200)]
mb.BARRIER = 0                  # светящейся сетки нет: край поля показывает туман
mb.AMBIENT = 9                  # 05.12.2026: было 12 — стороны в тени были почти как на солнце
mb.SUN_SHADOW = 0.6             # тени роботов как запечённые тени первой звезды
mb.TERRAIN_SAMPLE = 8           # 05.12.2026: тени построек запечены — шаг карты освещения мельче

isl.MAP_NAME = mb.MAP
isl.TERRAIN_SHADER = mb.TERRAIN
isl.HALF_X = isl.HALF_Y = mb.HALF
isl.PLAY_X = isl.PLAY_Y = lay.PLAY if NAV else lay.CLIP
isl.COARSE_CELL = 128
isl.CELL = 128 if NAV else 64

FOG_COLOR = (0.62, 0.30, 0.95)
FOG_OPAQUE = 300                # единиц тумана до полной непрозрачности
# 05.12.2026: две звезды. Карта освещения умножается на 4 и упирается в 255: если одна звезда
# сама даёт полную яркость, тень другой заполняется её светом и пропадает. Поэтому яркость
# подобрана так, что освещённое едва доходит до предела:
#   первая (фиолетово-розовая, главная) — 100; в её тени остаются небо, рассеянный свет и вторая;
#   вторая (тёплая, слабая) — 42; в её тени остаются фиолетовые небо и первая звезда, поэтому
#   вторая тень слабее и фиолетовая (теряется тёплый свет).
SUN = (0.92, 0.72, 1.0, 100, 135, 36)   # цвет, яркость, азимут, высота (q3map_sun)
SUN2 = (1.0, 0.86, 0.62, 42, 345, 52)   # q3map_sun2
WORLD_COLOR = '0.78 0.58 1.0'   # рассеянный свет q3map
SKY_COLOR = '0.80 0.56 1.06'    # свет неба: build_spires.sh -skycolor
SHEEN = {sp.GOLD: 1.0, sp.GOLD_DARK: 0.7, sp.ENAMEL: 0.55, sp.AMBER: 1.0, sp.CRYSTAL_DARK: 0.6, sp.GEM_DARK: 0.5}    # отблеск
GLINT = {sp.GOLD: 0.75, sp.GOLD_DARK: 0.5, sp.ENAMEL: 0.35, sp.AMBER: 1.0, sp.CRYSTAL_DARK: 0.55, sp.GEM_DARK: 0.4}  # блик солнц
BOUNDARY_LIGHT = (0.75, 0.35, 1.0)
CRYSTAL_LIGHT = (0.45, 0.85, 1.0)
GEM_LIGHT = (0.30, 0.55, 1.0)       # голубее: голубой на жёлтом золоте давал зелёные пятна

isl.SKY_SHADER = 'spires_sky'
isl.EXTRA_DEFINED.update({'textures/walker/spires_sky', 'textures/walker/spires_fog', 'textures/walker/spires_fog_hidden'})
# 05.12.2026: тени построек от обеих звёзд запекает q3map (модели — по вершинам, плитка — в карты
# освещения). Игровые теневые объёмы давали на изогнутых лапах угловатые пятна: выпуклые формы
# грубее модели, и постройка затеняла сама себя. Формы теней карта не пишет (только для затенения).
isl.BAKED_SUN_SHADOW |= {sp.GOLD, sp.GOLD_DARK, sp.IVORY, sp.ENAMEL, sp.AMBER, sp.CRYSTAL_DARK, sp.GEM_DARK}
isl.BEVEL_SHADERS |= {'sp_wall'}            # 05.12.2026: скруглённые кромки террас и пандусов
isl.BEVEL_RADIUS = 5.0
isl.LIGHTMAP_SAMPLE_SIZE.update({'sp_tiles': 8, 'sp_wall': 8})
TILE_UNITS = 256                # повтор плитки на полу и террасах
_original_scale = isl.texture_scale


def texture_scale(shader):
    name = shader.split('/')[-1]
    if name == 'sp_tiles':
        return TILE_UNITS / 512
    return _original_scale(shader)


isl.texture_scale = texture_scale


# ================================================================ текстуры

def tex_pad(letter, seed):
    """площадка маяка: тёмное золото, резные кольца, голубое кольцо и буква."""
    image = np.array(sp.tex_gold(seed, (176, 146, 56), size=256)).astype(float)
    coords = np.arange(256) + 0.5
    px, py = np.meshgrid(coords, coords)
    radius = np.hypot(px - 128, py - 128)
    for ring in (60, 84):
        image = sp._engrave(image, radius - ring, 1.6, 0.4)
    pil = Image.fromarray(np.clip(image, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(pil)
    draw.ellipse((14, 14, 242, 242), outline=(90, 220, 255), width=11)
    draw.ellipse((38, 38, 218, 218), outline=(150, 235, 255), width=3)
    font = ImageFont.truetype(isl.FONT_TITLE, 140)
    draw.text((128, 132), letter, font=font, fill=(236, 226, 196), anchor='mm')
    return pil


def sun_vector(sun):
    azimuth, elevation = math.radians(sun[4]), math.radians(sun[5])
    return np.array([math.cos(elevation) * math.cos(azimuth), math.cos(elevation) * math.sin(azimuth), math.sin(elevation)])


def make_textures():
    if NAV:                     # копии для навигации картинки не нужны
        return
    env = sp.tex_env([(sun_vector(SUN), (1.0, 0.86, 0.80), 0.95, 0.22), (sun_vector(SUN2), (1.0, 0.85, 0.50), 0.6, 0.24)])
    glint = sp.tex_env([(sun_vector(SUN), (1.0, 0.82, 0.62), 1.0, 0.13), (sun_vector(SUN2), (1.0, 0.86, 0.45), 0.8, 0.14)], dark=True)
    for name, image in (('sp_tiles', sp.tex_tiles()), (sp.GOLD, sp.tex_gold(511)), (sp.GOLD_DARK, sp.tex_gold(512, (172, 142, 52))),
                        (sp.IVORY, sp.tex_ivory(521)), ('sp_wall', sp.tex_wall()), (sp.GLOW, sp.tex_glow()),
                        (sp.CRYSTAL, sp.tex_crystal()), (sp.ENAMEL, sp.tex_enamel()), (sp.GEM, sp.tex_gem()),
                        ('sp_env', env), ('sp_glint', glint), ('sp_haze', sp.tex_haze()),
                        (sp.AMBER, sp.tex_amber()), (sp.CRYSTAL_DARK, sp.tex_crystal_dark()), (sp.GEM_DARK, sp.tex_gem_dark()),
                        (sp.CRYSTAL_FLICKER, sp.tex_crystal())) + \
            tuple((f'sp_crack{index}', sp.tex_crack(900 + index)) for index in range(CRACK_VARIANTS)):
        isl.save_texture(f'textures/walker/{name}', image)
    for index, letter in enumerate('ABCDE'):
        isl.save_texture(f'textures/walker/sp_beacon_{letter.lower()}', tex_pad(letter, 560 + index))
    # 05.12.2026: кадры мигающего кристалла (flicker): тусклый и погасший, кадр «горит» с альфой
    crystal = np.array(sp.tex_crystal()).astype(float)
    for name, level in (('sp_flicker_dim', 0.45), ('sp_flicker_off', 0.16)):
        isl.save_texture(f'textures/walker/{name}', Image.fromarray(np.clip(crystal * level + 10, 0, 255).astype(np.uint8)))
    for name, alpha in (('sp_flicker_cover', 255), ('sp_flicker_clear', 0)):
        rgba = np.dstack([crystal, np.full(crystal.shape[:2], alpha)]).astype(np.uint8)
        path = os.path.join(isl.DATA, f'textures/walker/{name}.tga')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        Image.fromarray(rgba, 'RGBA').save(path)
    # склоны за туманом рельеф помечает скалой (их почти не видно; та же текстура, что у других карт)
    isl.save_texture('textures/walker/rock', isl.tex_rock(21))


isl.make_textures = make_textures


def spires_colormap():
    """цветовая карта рельефа: почти белая (плитка сама задаёт цвет), крупные пятна потемнее,
    у тумана — фиолетовый отсвет."""
    size = 1024
    span = 2 * mb.HALF
    coords = -mb.HALF + (np.arange(size) + 0.5) * span / size
    world_x, world_y = np.meshgrid(coords, -coords)
    noise = isl.fft_noise(size, 2.2, 571)
    base = np.ones((size, size, 3)) * 246
    base *= (0.95 + 0.05 * noise)[..., None]
    edge = np.maximum(np.abs(world_x), np.abs(world_y))
    glow = np.clip(1 - np.abs(edge - lay.PLAY) / 260, 0, 1) ** 1.5
    base = base * (1 - glow[..., None] * 0.25) + np.array([210, 150, 255]) * glow[..., None] * 0.25
    base *= ground_occlusion(world_x, world_y)[..., None]
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))


def simple_hulls():
    """выпуклые формы теней для затенения, упрощённые до 110 вершин: у колец массивных
    зданий по тысяче точек, и плоскостей у оболочки сотни (память и время)."""
    from scipy.spatial import ConvexHull
    hulls = []
    for _, points in props.CASTERS:
        try:
            hull = ConvexHull(points)
            vertices = points[hull.vertices]
            if len(vertices) > 110:
                vertices = vertices[np.linspace(0, len(vertices) - 1, 110).astype(int)]
                hull = ConvexHull(vertices)
        except Exception:
            continue
        hulls.append((vertices.min(axis=0), vertices.max(axis=0), hull.equations))
    return hulls


isl._ao_hulls = simple_hulls
isl.AO_RAYS = 40


GROUND_AO_RADIUS = 260          # тень у основания: препятствия ближе этого
GROUND_AO_RAYS = 40
GROUND_AO_STRENGTH = 0.62


def ground_occlusion(world_x, world_y):
    """05.12.2026: затенение плитки у основания построек (доля закрытого неба над точкой по
    формам теней), чтобы под постройкой тень была всегда, с любой стороны солнца."""
    if NAV:
        return np.ones(world_x.shape)
    hulls = isl._ao_hulls()
    directions = isl._sky_directions(GROUND_AO_RAYS)
    blocked = np.zeros(world_x.shape + (GROUND_AO_RAYS,), dtype=bool)
    inside = np.maximum(np.abs(world_x), np.abs(world_y)) < lay.PLAY + 40
    for mins, maxs, planes in hulls:
        if mins[2] > lay.BASE_Z + 120:      # высоко над землёй (кристаллы)
            continue
        near = inside & (world_x > mins[0] - GROUND_AO_RADIUS) & (world_x < maxs[0] + GROUND_AO_RADIUS) & \
            (world_y > mins[1] - GROUND_AO_RADIUS) & (world_y < maxs[1] + GROUND_AO_RADIUS)
        all_rows, all_cols = np.nonzero(near)
        normals, offsets = planes[:, :3], planes[:, 3]
        facing = directions @ normals.T
        entering = facing < -1e-9
        leaving = facing > 1e-9
        chunk = max(200, int(4e6 / (GROUND_AO_RAYS * len(planes))))
        for first in range(0, len(all_rows), chunk):
            rows, cols = all_rows[first:first + chunk], all_cols[first:first + chunk]
            origins = np.stack([world_x[rows, cols], world_y[rows, cols], np.full(len(rows), lay.BASE_Z + 2.0)], axis=1)
            start = -(origins @ normals.T + offsets)
            with np.errstate(divide='ignore', invalid='ignore'):
                limit = start[:, None, :] / facing[None, :, :]
            t_enter = np.where(entering[None], limit, -np.inf).max(axis=2)
            t_exit = np.where(leaving[None], limit, np.inf).min(axis=2)
            parallel_out = ((~entering & ~leaving)[None] & (start[:, None, :] < 0)).any(axis=2)
            hit = (t_enter < t_exit) & (t_exit > 0.5) & (t_enter < GROUND_AO_RADIUS) & ~parallel_out
            blocked[rows, cols] |= hit
    visible = 1 - blocked.mean(axis=2)
    factor = 1 - GROUND_AO_STRENGTH * (1 - visible)
    # мягкий край: чуть размыть (колормап 5 единиц на точку)
    from scipy.ndimage import gaussian_filter
    factor = gaussian_filter(factor, 1.2)
    print(f'ground occlusion: min {factor.min():.2f}')
    return np.clip(factor, 0.4, 1)


isl.make_colormap = spires_colormap


# ================================================================ небо

def sky_color(direction):
    """фиолетовое небо: от розово-сиреневого горизонта к тёмно-фиолетовому зениту, светящиеся
    туманности, крупная планета и бледная луна, звёзды в зените."""
    elevation = direction[..., 2]
    up = np.clip(elevation, 0, 1)[..., None]
    horizon = np.array([214, 150, 232])
    zenith = np.array([52, 26, 96])
    below = np.array([150, 90, 190])
    color = horizon * (1 - up ** 0.5) + zenith * up ** 0.5
    color = np.where(elevation[..., None] < 0, below + (horizon - below) * np.clip(1 + elevation * 5, 0, 1)[..., None], color)
    local = np.random.default_rng(57)
    nebula = np.zeros(direction.shape[:-1])
    for octave in range(6):
        frequency = 2.0 * 2 ** octave
        for _ in range(3):
            axis = local.normal(0, 1, 3)
            axis /= np.linalg.norm(axis)
            nebula += np.sin((direction @ axis) * frequency + local.random() * 6.28) / (1.7 ** octave)
    cloud = np.clip((nebula - 0.2) * 0.8, 0, 1) * np.clip(elevation * 5 + 0.2, 0, 1)
    color = color + cloud[..., None] * np.array([120, 60, 150]) * 0.8
    bright = np.clip((nebula - 1.0) * 1.2, 0, 1) * np.clip(elevation * 4, 0, 1)
    color = color + bright[..., None] * np.array([90, 140, 255]) * 0.6
    # звёзды
    stars = np.zeros(direction.shape[:-1])
    for _ in range(4):
        axis = local.normal(0, 1, 3)
        axis /= np.linalg.norm(axis)
        stars += np.sin((direction @ axis) * 900 + local.random() * 6.28)
    stars = np.clip((stars - 3.4) * 4, 0, 1) * np.clip(elevation * 3 - 0.3, 0, 1)
    color = color + stars[..., None] * 200
    # планета и луна
    for azimuth, height, size, tone, rim in ((40, 24, 0.17, (150, 100, 200), (255, 190, 255)), (205, 52, 0.06, (220, 210, 240), (255, 255, 255))):
        center = np.array([math.cos(math.radians(height)) * math.cos(math.radians(azimuth)),
                           math.cos(math.radians(height)) * math.sin(math.radians(azimuth)), math.sin(math.radians(height))])
        angle = np.arccos(np.clip(direction @ center, -1, 1))
        disc = np.clip((size - angle) / 0.004, 0, 1)
        side = np.clip(0.5 + 0.5 * (direction @ np.array([0.0, -0.6, 0.8])), 0, 1)
        planet = np.array(tone) * (0.35 + 0.65 * side[..., None])
        halo = np.clip(1 - (angle - size) / 0.05, 0, 1) * (angle > size)
        color = color * (1 - disc[..., None]) + planet * disc[..., None] + halo[..., None] * np.array(rim) * 0.25
    # свечение вокруг солнца
    closeness = np.clip(direction @ sun_vector(SUN), 0, 1)
    color = color + np.array([255, 210, 255]) * (closeness ** 30 * 0.45 + closeness ** 500 * 1.4)[..., None]
    # вторая звезда: меньше, тёплая, со своим ореолом
    closeness = np.clip(direction @ sun_vector(SUN2), 0, 1)
    disc = np.clip((closeness - 0.99965) / 0.00008, 0, 1)
    color = color * (1 - disc[..., None]) + np.array([255, 244, 214]) * disc[..., None]
    color = color + np.array([255, 210, 150]) * (closeness ** 60 * 0.30 + closeness ** 900 * 0.9)[..., None]
    return np.clip(color, 0, 255)


def make_sky():
    if NAV:
        return
    size = 512
    axis_map = [(3, -1, 2), (-3, 1, 2), (1, 3, 2), (-1, -3, 2), (-2, -1, 3), (2, -1, -3)]
    texorder = [0, 2, 1, 3, 4, 5]
    suffix = ['rt', 'bk', 'lf', 'ft', 'up', 'dn']
    v_index, u_index = np.mgrid[0:size, 0:size] + 0.5
    s_coord = u_index / size * 2 - 1
    t_coord = 1 - v_index / size * 2
    base = np.stack([s_coord, t_coord, np.ones_like(s_coord)], axis=-1)
    for axis, mapping in enumerate(axis_map):
        direction = np.zeros_like(base)
        for component, source in enumerate(mapping):
            value = base[..., abs(source) - 1]
            direction[..., component] = value if source > 0 else -value
        direction /= np.linalg.norm(direction, axis=-1, keepdims=True)
        image = Image.fromarray(sky_color(direction).astype(np.uint8))
        isl.save_texture(f'env/spires_sky_{suffix[texorder[axis]]}', image)


isl.make_sky = make_sky


# ================================================================ рельеф и оболочка

def coarse_height_map():
    """плитка ровная до стены в тумане; за ней земля поднимается (её скрывает туман)."""
    step = isl.COARSE_CELL
    xs = np.arange(-mb.HALF, mb.HALF + 1, step, dtype=float)
    ys = np.arange(-mb.HALF, mb.HALF + 1, step, dtype=float)
    grid_x, grid_y = np.meshgrid(xs, ys)
    outside = np.maximum(np.abs(grid_x), np.abs(grid_y)) - (lay.CLIP + 64)
    rise = np.clip(outside / (mb.HALF - lay.CLIP - 160), 0, 1)
    height = mb.BASE_Z + 260 * rise * rise * (3 - 2 * rise)
    return xs, ys, height


isl.coarse_height_map = coarse_height_map


def fog_brush(x0, y0, x1, y1, z0, z1, visible):
    """объём тумана: видна только грань visible ('n', 's', 'e', 'w') — по ней движок считает
    глубину тумана (робот растворяется постепенно); остальные грани невидимые (nodraw)."""
    brush = isl.Brush(True)
    def shader(side):
        return isl.tex('spires_fog' if side == visible else 'spires_fog_hidden')
    brush.face([(0, 0, z1), (1, 0, z1), (0, 1, z1)], shader('top'))
    brush.face([(0, 0, z0), (1, 0, z0), (0, 1, z0)], shader('bottom'))
    brush.face([(x0, y0, z0), (x0, y1, z0), (x0, y1, z1)], shader('w'))
    brush.face([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1)], shader('e'))
    brush.face([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1)], shader('s'))
    brush.face([(x0, y1, z0), (x1, y1, z0), (x1, y1, z1)], shader('n'))
    isl.BRUSHES.append((brush, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)))


def add_hull():
    """оболочка неба, четыре полосы тумана по краю поля, невидимая стена в тумане."""
    margin = 16
    low, high = isl.TERRAIN_BOTTOM - 64, 1700
    half, play = mb.HALF, lay.PLAY
    sky = isl.SKY_SHADER
    for bx0, by0, bz0, bx1, by1, bz1, shader in [
            (-half - margin, -half - margin, low - margin, half + margin, half + margin, low, 'common/caulk'),
            (-half - margin, -half - margin, high, half + margin, half + margin, high + margin, sky),
            (-half - margin, -half - margin, low, -half, half + margin, high, sky),
            (half, -half - margin, low, half + margin, half + margin, high, sky),
            (-half, -half - margin, low, half, -half, high, sky),
            (-half, half, low, half, half + margin, high, sky)]:
        isl.add_box(bx0, by0, bz0, bx1, by1, bz1, shader, shader, shader, detail=False)
    fog_brush(-half, play, half, half, low, high - 2, 's')
    fog_brush(-half, -half, half, -play, low, high - 2, 'n')
    fog_brush(-half, -play, -play, play, low, high - 2, 'e')
    fog_brush(play, -play, half, play, low, high - 2, 'w')
    clip = 'common/clip'
    wall = isl.PLAY_X
    thickness = 32
    for bx0, by0, bx1, by1 in [(-wall - thickness, -wall - thickness, wall + thickness, -wall),
                               (-wall - thickness, wall, wall + thickness, wall + thickness),
                               (-wall - thickness, -wall, -wall, wall), (wall, -wall, wall + thickness, wall)]:
        isl.add_box(bx0, by0, low, bx1, by1, high - 8, clip, clip, clip)


isl.add_hull = add_hull


# ================================================================ террасы, пандусы, маяки

def ccw(points):
    area = sum(points[index][0] * points[(index + 1) % len(points)][1] - points[(index + 1) % len(points)][0] * points[index][1]
               for index in range(len(points)))
    return list(points) if area > 0 else list(reversed(points))


TERRACE_TOP = lay.BASE_Z + lay.TERRACE


def terraces():
    for name in lay.TERRACES:
        polygon = ccw(lay.terrace_polygon(name))
        isl.add_prism(polygon, lay.BASE_Z - 16, TERRACE_TOP, 'sp_tiles', 'sp_wall')
    for name, azimuth, width in lay.RAMPS:
        corners, out, edge = lay.ramp_quad(name, azimuth, width)
        polygon = ccw(corners)
        inner_a, inner_b, outer_a = corners[0], corners[1], corners[2]
        top_inner = TERRACE_TOP     # начало пандуса под краем террасы на её уровне: у края ступенька 3
        top_points = [(inner_a[0], inner_a[1], top_inner), (outer_a[0], outer_a[1], lay.BASE_Z), (inner_b[0], inner_b[1], top_inner)]
        # плоскость через три точки: две у террасы на одной высоте, третья снаружи на земле
        first, second, third = (np.array(point) for point in top_points)
        if np.cross(second - first, third - first)[2] < 0:
            top_points = [top_points[0], top_points[2], top_points[1]]
        isl.add_prism([(round(px), round(py)) for px, py in polygon], lay.BASE_Z - 16, None, 'sp_tiles', 'sp_wall',
                      top_points=[(round(px), round(py), pz) for px, py, pz in top_points])


def floor_at(x, y):
    """высота пола в точке: терраса или плитка (пандусы не нужны: на них постройки не стоят)."""
    for name in lay.TERRACES:
        polygon = lay.terrace_polygon(name)
        inside = False
        for index in range(len(polygon)):
            ax, ay = polygon[index]
            bx, by = polygon[(index + 1) % len(polygon)]
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                inside = not inside
        if inside:
            return TERRACE_TOP
    return lay.BASE_Z


def beacon_pad(letter, x, y):
    floor = floor_at(x, y)
    radius = lay.BEACON_RADIUS
    pad = isl.polygon_regular(x, y, radius, 24)
    scale = 2 * radius / 228
    shift = (128 - x / scale, 128 + y / scale)
    isl.add_prism(pad, floor - 8, floor + 3, f'sp_beacon_{letter}', 'sp_gold_dark', isl.CAULK, True, None, shift, scale)
    return floor + 3


# ================================================================ постройки

LIGHTS = []                     # (x, y, z, яркость, цвет)


def lod_prop(name, build):
    """ближняя и дальняя детализации; формы теней и столкновения — только от ближней."""
    near, result = build(True)
    props._caster_pause[0] = 1
    far, _ = build(False)
    props._caster_pause[0] = 0
    props.add_lod_prop(name, near, far)
    return result


def buildings():
    counts = {}
    for item in lay.BUILDINGS:
        kind = item[0]
        counts[kind] = counts.get(kind, 0) + 1
        name = f'sp_{kind}{counts[kind]}'
        if kind == 'nexus':
            _, x, y, radius, height, claws, turn, style = item[:8]
            damage = item[8] if len(item) > 8 else {}
            base = floor_at(x, y)
            def build(detail, x=x, y=y, base=base, radius=radius, height=height, claws=claws, turn=turn, style=style, damage=damage):
                return sp.nexus(x, y, base, radius, height, claws, turn, style, detail, damage)
            collision, top, fallen = lod_prop(name, build)
            # 05.12.2026 (пользователь: «сюда хорошо заходить на этот уступчик»): цоколь - ступень
            # PLINTH - 2 = 16 (робот шагает на 18), ядро и лапы - отдельно; раньше столкновение было
            # одной призмой по внешнему краю лап на треть высоты здания, на цоколь не зайти
            outline = sp.rounded_ngon(claws, radius * 1.04, 0.34, 2, math.radians(turn))
            isl.add_prism(ccw([(x + px, y + py) for px, py in outline]), base - 8, base + sp.PLINTH - 2, 'clip_solid', 'clip_solid', 'clip_solid')
            core = sp.rounded_ngon(claws, radius * sp.NEXUS_STYLES[style]['tiers'][0][1] * 1.03, 0.34, 2, math.radians(turn))
            isl.add_prism(ccw([(x + px, y + py) for px, py in core]), base + sp.PLINTH - 4, top, 'clip_solid', 'clip_solid', 'clip_solid')
            for hull in collision[1:]:
                isl.add_hull_brush(hull, 'clip_solid')
            for hull in fallen:
                isl.add_hull_brush(hull, 'clip_solid')
            LIGHTS.append((x, y, top + height * 0.2, 420, CRYSTAL_LIGHT))
        elif kind == 'spire':
            _, x, y, height, radius, variant = item[:6]
            damage = item[6] if len(item) > 6 else {}
            base = floor_at(x, y)
            def build(detail, x=x, y=y, base=base, height=height, radius=radius, variant=variant, damage=damage):
                return sp.spire(x, y, base, height, radius, variant, detail, damage)
            collision, fallen = lod_prop(name, build)
            isl.add_hull_brush(collision, 'clip_solid')
            for hull in fallen:
                isl.add_hull_brush(hull, 'clip_solid')
        elif kind == 'arch':
            _, x0, y0, x1, y1, height = item[:6]
            options = item[6] if len(item) > 6 else {}
            damage = {key: value for key, value in options.items() if key != 'crystal'}
            base = min(floor_at(x0, y0), floor_at(x1, y1))
            def build(detail, x0=x0, y0=y0, x1=x1, y1=y1, base=base, height=height, damage=damage, crystal=options.get('crystal', 'none')):
                return sp.arch((x0, y0), (x1, y1), base, height, detail, damage, crystal)
            for piece in lod_prop(name, build):
                isl.add_hull_brush(piece, 'clip_solid')
        elif kind == 'dome':
            _, x, y, radius, height = item[:5]
            crystal = item[5] if len(item) > 5 else 'dark'
            base = floor_at(x, y)
            def build(detail, x=x, y=y, base=base, radius=radius, height=height, crystal=crystal):
                mesh, top, cap, extra = sp.dome(x, y, base, radius, height, detail, crystal)
                return mesh, (top, cap, extra)
            top, cap, extra = lod_prop(name, build)
            isl.add_prism(isl.polygon_regular(x, y, radius + 2, 24), base - 8, top, 'clip_solid', 'clip_solid', 'clip_solid')
            isl.add_hull_brush(cap, 'clip_solid')
            for hull in extra:
                isl.add_hull_brush(hull, 'clip_solid')
        elif kind == 'pylon':
            _, x, y, turn = item[:4]
            crystal = item[4] if len(item) > 4 else 'dark'
            base = floor_at(x, y)
            def build(detail, x=x, y=y, base=base, turn=turn, crystal=crystal):
                return sp.pylon(x, y, base, turn, detail, crystal)
            collision, extra = lod_prop(name, build)
            isl.add_hull_brush(collision, 'clip_solid')
            for hull in extra:
                isl.add_hull_brush(hull, 'clip_solid')
        elif kind == 'wall':
            _, cx, cy, radius, start, end, height, where = item[:8]
            ends = item[8] if len(item) > 8 else ('round', 'round')
            base = lay.BASE_Z if where == 0 else TERRACE_TOP
            def build(detail, cx=cx, cy=cy, radius=radius, start=start, end=end, base=base, height=height, ends=ends):
                return sp.wall(cx, cy, radius, start, end, base, height, detail, ends)
            for quad in lod_prop(name, build):
                isl.add_prism([(round(px), round(py)) for px, py in quad], base - 8, base + height, 'clip_solid', 'clip_solid', 'clip_solid')
        elif kind == 'crystal':
            _, x, y, z = item
            def build(detail, x=x, y=y, z=z):
                return sp.great_crystal(x, y, TERRACE_TOP + z, detail), None
            lod_prop(name, build)
            LIGHTS.append((x, y, TERRACE_TOP + z, 900, CRYSTAL_LIGHT))
            LIGHTS.append((x, y, TERRACE_TOP + 90, 260, CRYSTAL_LIGHT))
    # голубые овалы светят на золото вокруг (только не погасшие)
    for x, y, z in sp.GEM_LIGHTS:
        LIGHTS.append((x, y, z, 26, GEM_LIGHT))
    print('buildings:', counts, 'gem lights:', len(sp.GEM_LIGHTS), 'glowing crystals (haze):', len(sp.HAZE))


CRACK_VARIANTS = 6
CRACK_SIZE = 256                 # трещина — квадрат 256 x 256 (текстура 512: полединицы на точку)


def convex_depth(polygon, x, y):
    """насколько точка внутри выпуклого многоугольника (меньше нуля — снаружи на столько)."""
    points = np.asarray(polygon, dtype=float)
    area = np.sum(points[:, 0] * np.roll(points[:, 1], -1) - np.roll(points[:, 0], -1) * points[:, 1])
    sign = 1 if area > 0 else -1
    depth = 1e9
    for index in range(len(points)):
        ax, ay = points[index]
        bx, by = points[(index + 1) % len(points)]
        length = math.hypot(bx - ax, by - ay)
        depth = min(depth, sign * (-(by - ay) * (x - ax) + (bx - ax) * (y - ay)) / length)
    return depth


def cracks():
    """05.12.2026: трещины на плитке — тонкие браши с картинкой трещины (умножение), квадраты по
    сетке 256 вдали от построек, террас, пандусов и края; на центральной террасе — три своих.
    Возвращает текст шейдеров."""
    if NAV:
        return ''
    local = np.random.default_rng(907)
    feet = lay.footprints()
    raised = [lay.terrace_polygon(name) for name in lay.TERRACES] + \
        [lay.ramp_quad(name, bearing, width)[0] for name, bearing, width in lay.RAMPS]

    def clear(x, y, margin):
        for shape_kind, shape, height, floor in feet:
            if shape_kind == 'circle':
                cx, cy, radius = shape
                if math.hypot(x - cx, y - cy) < radius + margin:
                    return False
            else:
                (ax, ay), (bx, by), half = shape
                length = math.hypot(bx - ax, by - ay) or 1
                t = min(max(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / length ** 2, 0), 1)
                if math.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay)) < half + margin:
                    return False
        return all(convex_depth(polygon, x, y) < -margin for polygon in raised)

    squares = []
    cells = [(gx, gy) for gx in range(-6, 6) for gy in range(-6, 6)]
    local.shuffle(cells)
    for gx, gy in cells:
        x0, y0 = gx * CRACK_SIZE, gy * CRACK_SIZE
        if max(abs(x0), abs(y0), abs(x0 + CRACK_SIZE), abs(y0 + CRACK_SIZE)) > lay.PLAY - 60:
            continue
        if clear(x0 + CRACK_SIZE / 2, y0 + CRACK_SIZE / 2, CRACK_SIZE * 0.5) and local.random() < 0.6:
            squares.append((x0, y0, lay.BASE_Z))
    for x0, y0 in ((-128, -300), (60, 110), (-260, -60)):      # центральная терраса
        squares.append((x0, y0, TERRACE_TOP))
    for index, (x0, y0, floor) in enumerate(squares):
        variant = index % CRACK_VARIANTS
        scale = CRACK_SIZE / 512
        polygon = [(x0, y0), (x0 + CRACK_SIZE, y0), (x0 + CRACK_SIZE, y0 + CRACK_SIZE), (x0, y0 + CRACK_SIZE)]
        isl.add_prism(polygon, floor, floor + 1, f'sp_crack{variant}', 'ao_side', 'ao_side', True, None,
                      (-x0 / scale, (y0 + CRACK_SIZE) / scale), scale)
    shaders = []
    for variant in range(CRACK_VARIANTS):
        shaders.append(f"""textures/walker/sp_crack{variant}
{{
	qer_editorimage textures/walker/sp_crack{variant}.tga
	surfaceparm nolightmap
	surfaceparm nonsolid
	surfaceparm trans
	surfaceparm nomarks
	polygonOffset
	{{
		clampmap textures/walker/sp_crack{variant}.jpg
		blendFunc GL_DST_COLOR GL_ZERO
		rgbGen identity
	}}
}}
""")
    print('cracks:', len(squares))
    return '\n'.join(shaders)


def layout():
    terraces()
    if not NAV:
        for name in lay.TERRACES:
            isl.ao_decal(f'sp_{name}', ccw(lay.terrace_polygon(name)), TERRACE_TOP)
    pads = {}
    for letter, (x, y) in lay.BEACONS.items():
        pads[letter] = (x, y, beacon_pad(letter, x, y))
    buildings()
    # фиолетовые лампы вдоль тумана: отсвет на плитке у края
    step = 340
    for along in range(-lay.PLAY + step // 2, lay.PLAY, step):
        for x, y in ((along, lay.PLAY + 30), (along, -lay.PLAY - 30), (lay.PLAY + 30, along), (-lay.PLAY - 30, along)):
            LIGHTS.append((x, y, lay.BASE_Z + 70, 260, BOUNDARY_LIGHT))
    return pads


mb.layout = layout


# ================================================================ шейдеры

TERRAIN_SHADER_TEXT = """textures/walker/{terrain}
{{
	qer_editorimage textures/walker/sp_tiles.tga
{sample}	{{
		map $lightmap
		rgbGen identity
	}}
	{{
		map textures/walker/sp_tiles.jpg
		blendFunc GL_DST_COLOR GL_ZERO
		rgbGen identity
		tcGen vector ( {tile:.8f} 0 0 ) ( 0 {neg_tile:.8f} 0 )
	}}
	{{
		clampmap textures/walker/{colormap}.jpg
		blendFunc GL_DST_COLOR GL_ZERO
		rgbGen identity
		tcGen vector ( {sx:.8f} 0 0 ) ( 0 {sy:.8f} 0 )
		tcMod transform 1 0 0 1 0.5 0.5
	}}
}}
"""


def extra_shaders():
    fog = """textures/walker/{name}
{{
	qer_editorimage textures/walker/sp_glow.tga
	surfaceparm trans
	surfaceparm nonsolid
	surfaceparm fog
	surfaceparm nolightmap
	surfaceparm nomarks
{extra}	fogparms ( {r:.3f} {g:.3f} {b:.3f} ) {opaque}
}}
"""
    text = ''
    for name, extra in (('spires_fog', ''), ('spires_fog_hidden', '\tsurfaceparm nodraw\n')):
        text += fog.format(name=name, extra=extra, r=FOG_COLOR[0], g=FOG_COLOR[1], b=FOG_COLOR[2], opaque=FOG_OPAQUE)
    r, g, b, intensity, azimuth, elevation = SUN
    text += f"""textures/walker/spires_sky
{{
	qer_editorimage env/spires_sky_up.tga
	surfaceparm sky
	surfaceparm noimpact
	surfaceparm nolightmap
	surfaceparm nomarks
	q3map_sun {r} {g} {b} {intensity} {azimuth} {elevation}
	q3map_sun2 {SUN2[0]} {SUN2[1]} {SUN2[2]} {SUN2[3]} {SUN2[4]} {SUN2[5]}
	q3map_surfacelight 0
	skyparms env/spires_sky - -
}}
"""
    text += """textures/walker/sp_haze
{
	qer_editorimage textures/walker/sp_haze.tga
	nopicmip
	cull none
	surfaceparm nolightmap
	surfaceparm trans
	surfaceparm nonsolid
	surfaceparm nomarks
	{
		clampmap textures/walker/sp_haze.jpg
		blendFunc GL_ONE GL_ONE
		rgbGen vertex
	}
}
"""
    return text


def sheen(text):
    """05.12.2026: отблеск золота и эмали — вторая ступень по карте окружения
    (tcGen environmentUp: два солнца и небо), сложение с цветом поверхности."""
    blocks = text.split('\ntextures/')
    out = []
    for block in blocks:
        head = block.split('\n', 1)[0].strip()
        for material, strength in SHEEN.items():
            if head.startswith(f'walker/v_{material}_lod') or head == f'walker/v_{material}':
                glint = GLINT[material]
                stage = (f"\t{{\n\t\tclampmap textures/walker/sp_env.jpg\n\t\tblendFunc GL_DST_COLOR GL_ONE\n"
                         f"\t\ttcGen environmentUp\n\t\trgbGen const ( {strength} {strength} {strength} )\n\t}}\n"
                         f"\t{{\n\t\tclampmap textures/walker/sp_glint.jpg\n\t\tblendFunc GL_SRC_ALPHA GL_ONE\n"
                         f"\t\ttcGen environmentUp\n\t\trgbGen exactVertex\n\t\talphaGen const {glint}\n\t}}\n")
                marker = '\t\trgbGen exactVertex\n\t}\n'
                if marker in block:
                    block = block.replace(marker, marker + stage, 1)
                break
        out.append(block)
    return '\ntextures/'.join(out)


def emissive(text):
    """свечение и кристаллы: без освещения (полная яркость текстуры), без игровых теней."""
    blocks = text.split('\ntextures/')
    out = []
    for block in blocks:
        head = block.split('\n', 1)[0].strip()
        # только светящиеся (погасшие sp_crystal_dark и sp_gem_dark освещаются как обычно)
        if re.match(r'walker/v_(sp_glow|sp_crystal|sp_gem)(_lod|$)', head):
            block = block.replace('rgbGen exactVertex', 'rgbGen identity')
            block = block.replace('{\n', '{\n\tsurfaceparm nolightmap\n\treceiveNoShadows\n', 1)
        out.append(block)
    return '\ntextures/'.join(out)


def glass(text):
    """05.12.2026 (пользователь: «кристалл надо сделать не чёрным, а прозрачно-серым»): погасшие
    кристаллы - полупрозрачное серое стекло: текстура с освещением по вершинам и альфой 0.45, поверх
    отблеск окружения; без крупного рисунка (умножение затемняло бы то, что за стеклом), без тени
    в q3map (trans)."""
    blocks = text.split('\ntextures/')
    out = []
    for block in blocks:
        head = block.split('\n', 1)[0].strip()
        if re.match(rf'walker/v_{sp.CRYSTAL_DARK}(_lod|$)', head):
            lines = block.split('\n')
            keep = [line for line in lines[1:] if line.startswith('\tqer_') or line.startswith('\tdeformVertexes')]
            block = (head + '\n{\n' + '\n'.join(keep) + '\n\tsurfaceparm trans\n\tsurfaceparm nomarks\n'
                     f'\t{{\n\t\tmap textures/walker/{sp.CRYSTAL_DARK}.jpg\n\t\tblendFunc GL_SRC_ALPHA GL_ONE_MINUS_SRC_ALPHA\n'
                     '\t\trgbGen exactVertex\n\t\talphaGen const 0.45\n\t}\n'
                     '\t{\n\t\tclampmap textures/walker/sp_env.jpg\n\t\tblendFunc GL_ONE GL_ONE\n'
                     '\t\ttcGen environmentUp\n\t\trgbGen const ( 0.22 0.22 0.25 )\n\t}\n}\n')
        out.append(block)
    return '\ntextures/'.join(out)


def flicker(text):
    """05.12.2026 (пользователь: «один из кристаллов должен мигать, как неисправная лампа дневного
    света»): кристалл над зданием северо-востока. Первая ступень - быстрая дробь (11 кадров/с:
    горит, гаснет, тускнеет); вторая поверх - кадр «горит» с альфой 1 или пустой с альфой 0
    (0.75 кадра/с): почти всё время кристалл ровно горит, дважды за 10.7 с проступает дробь -
    на 1.3 и на 2.7 с. Без освещения, как у светящихся."""
    blocks = text.split('\ntextures/')
    out = []
    on, dim, off = (f'textures/walker/{name}.jpg' for name in (sp.CRYSTAL_FLICKER, 'sp_flicker_dim', 'sp_flicker_off'))
    cover, clear = 'textures/walker/sp_flicker_cover.tga', 'textures/walker/sp_flicker_clear.tga'
    stutter = ' '.join([on, off, on, dim, off, on, off, dim])
    gate = ' '.join([cover, cover, cover, clear, cover, cover, clear, clear])
    for block in blocks:
        head = block.split('\n', 1)[0].strip()
        if re.match(rf'walker/v_{sp.CRYSTAL_FLICKER}(_lod|$)', head):
            lines = block.split('\n')
            keep = [line for line in lines[1:] if line.startswith('\tqer_') or line.startswith('\tdeformVertexes')
                    or line.startswith('\tsurfaceparm trans')]
            block = (head + '\n{\n' + '\n'.join(keep) + '\n\tsurfaceparm nolightmap\n\tsurfaceparm nomarks\n\treceiveNoShadows\n'
                     f'\t{{\n\t\tanimMap 11 {stutter}\n\t\trgbGen identity\n\t}}\n'
                     f'\t{{\n\t\tanimMap 0.75 {gate}\n\t\tblendFunc GL_SRC_ALPHA GL_ONE_MINUS_SRC_ALPHA\n\t\trgbGen identity\n\t}}\n}}\n')
        out.append(block)
    return '\ntextures/'.join(out)


# ================================================================ вывод

def patch_map(path):
    """worldspawn: фиолетовый рассеянный свет, границы тумана для игры; лампы."""
    with open(path, encoding='ascii') as file:
        text = file.read()
    text = text.replace('"_color" "0.75 0.82 0.9"', f'"_color" "{WORLD_COLOR}"', 1)
    hazes = sorted(sp.HAZE, key=lambda item: -item[3])[:40]
    haze = ' '.join(f'{round(x)} {round(y)} {round(z)} {round(radius)}' for x, y, z, radius in hazes)
    text = text.replace('"barrier" "0"', f'"barrier" "0"\n"fogzone" "{lay.PLAY} {lay.CLIP}"\n"haze" "{haze}"', 1)
    lines = [text.rstrip('\n')]
    for x, y, z, intensity, color in LIGHTS:
        lines.append('{')
        lines.append('"classname" "light"')
        lines.append(f'"origin" "{round(x)} {round(y)} {round(z)}"')
        lines.append(f'"light" "{intensity}"')
        lines.append(f'"_color" "{color[0]:.2f} {color[1]:.2f} {color[2]:.2f}"')
        lines.append('}')
    with open(path, 'w', encoding='ascii', newline='\n') as file:
        file.write('\n'.join(lines) + '\n')
    print('lights:', len(LIGHTS))


def levelshot():
    """план сверху для меню: плитка, террасы, постройки, маяки."""
    import spires_balance as balance
    grid_x, grid_y, level, kind, blocked, sight = balance.build()
    rgb = np.zeros(level.shape + (3,))
    rgb[...] = (150, 120, 170)
    rgb[kind == 1] = (205, 175, 120)
    rgb[kind == 2] = (180, 150, 115)
    rgb[kind == 0] = (168, 140, 110)
    rgb[sight > 0] = (238, 196, 92)
    image = Image.fromarray(rgb[::-1].astype(np.uint8)).resize((512, 512), Image.LANCZOS)
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(isl.FONT_TITLE, 26)
    for letter, (x, y) in lay.BEACONS.items():
        px, py = (x + lay.PLAY) / (2 * lay.PLAY) * 512, (lay.PLAY - y) / (2 * lay.PLAY) * 512
        radius = lay.BEACON_RADIUS / (2 * lay.PLAY) * 512
        draw.ellipse([px - radius, py - radius, px + radius, py + radius], outline=(90, 220, 255), width=3)
        draw.text((px, py), letter.upper(), font=font, fill=(255, 255, 255), anchor='mm')
    path = os.path.join(isl.DATA, 'levelshots', mb.MAP + '.jpg')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.convert('RGB').save(path, quality=90)


def main():
    isl.make_textures()
    isl.make_sky()
    isl.XS, isl.YS, isl.HEIGHTS = isl.height_map()
    isl.add_hull()
    isl.add_terrain()
    pads = layout()
    isl.save_texture('textures/walker/macro', isl.tex_macro(131))
    isl.save_texture('textures/walker/' + mb.COLORMAP, isl.make_colormap(), quality=90)
    text = isl.SHADERS.replace('// WALKER map shaders: wk_islands', '// WALKER map shaders: ' + mb.MAP)
    sample = f'\tq3map_lightmapsamplesize {mb.TERRAIN_SAMPLE}\n' if mb.TERRAIN_SAMPLE else ''
    text += TERRAIN_SHADER_TEXT.format(terrain=mb.TERRAIN, colormap=mb.COLORMAP, sx=1.0 / (2 * mb.HALF), sy=-1.0 / (2 * mb.HALF),
                                       tile=1.0 / TILE_UNITS, neg_tile=-1.0 / TILE_UNITS, sample=sample)
    text += isl.make_ao_decals()
    text += cracks()
    text += isl.lightmapped_shaders() + flicker(glass(sheen(emissive(isl.vertex_lit_shaders())))) + extra_shaders()
    text = isl.mark_no_sun_shadow(text)
    print('shadow shapes for the occlusion (not written: shadows are baked):', len(props.CASTERS))
    mb.write_shaders(text)
    mb.write_map(pads)
    patch_map(os.path.join(isl.COMPILE, 'maps', mb.MAP + '.map'))
    if not NAV:
        levelshot()


if __name__ == '__main__':
    main()
