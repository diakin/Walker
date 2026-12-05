"""Карта WALKER «Inferno» (wk_inferno) для захвата маяков (g_gametype 8), 05.12.2026.

python3 walker/tools/make_map_inferno.py <данные игры> <папка компиляции .../quake*/basewalker>

Атмосфера старых шутеров про ад: бурое небо в дыму, серый камень и тёмный кирпич с красными
прожилками, металл разрушенной базы, бурые скалы, лава. Текстуры свои (make_inferno_textures.py),
крупными пикселями, как в играх 90-х. Расстановка, маяки и проверка баланса - inferno_layout.py
и inferno_balance.py; поле 3400 x 3400, синие на севере, красные на юге. С востока поле
обрывается в лавовый провал: бровка из скальных глыб (сверху по ним можно пройти до края),
стенка вниз до дна под лавой, лава (surfaceparm lava, светит на скалы), за ней дальняя скальная
стена. Упавший робот погружается и исчезает (game/g_active.c, cgame/cg_players.c).

Постройки - браши: стены с арками (полукруглые из камня и кирпича, прямоугольные ворота с
полосами предупреждения у металла), колонны, баки, глыбы; скелет демона и мелкие скелеты -
модели (make_inferno_skeleton.py). Тени построек рисует игра (теневые объёмы по выпуклым
частям), тени скал и рельефа запекает q3map.

Сборка: walker/tools/build_inferno.sh <q3map> <bspc>.
"""
import math, os, sys, wave
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_map_beacons as mb          # подключает make_map_islands (sys.argv) и make_props
import inferno_layout as lay
import make_inferno_textures as itex
import make_inferno_skeleton as skeleton
isl = mb.isl
props = mb.props

mb.MAP = 'wk_inferno'
mb.TITLE = 'Inferno'
mb.SHADER_FILE = 'walker_inferno'
mb.TERRAIN = 'terrain_inferno'
mb.COLORMAP = 'inferno_colormap'
mb.PLAY = lay.PLAY
mb.HALF = lay.HALF
mb.BASE_Z = lay.BASE_Z
mb.BEACON_RADIUS = lay.BEACON_RADIUS
mb.BEACONS = lay.BEACONS
mb.SPAWN_Y = lay.SPAWN_Y
mb.SPAWN_XS = lay.SPAWN_XS
mb.INTERMISSION = ('-1500 -1750 620', '22 48 0')
mb.SPEAKERS = [(-900, 900), (-900, -900), (-120, 0)]
mb.AMBIENT = 9
mb.SUN_SHADOW = 0.42
mb.TERRAIN_SAMPLE = 16

isl.MAP_NAME = mb.MAP
isl.TERRAIN_SHADER = mb.TERRAIN
isl.HALF_X = isl.HALF_Y = mb.HALF
isl.PLAY_X = isl.PLAY_Y = mb.PLAY
isl.COARSE_CELL = 64
isl.CELL = 64
isl.TERRAIN_BOTTOM = lay.LAVA_FLOOR - 64
# солнце низкое, красноватое, с северо-запада (тени к юго-востоку); дымка цвета горизонта
isl.SUN_AZIMUTH = 128.0
isl.SUN_ELEVATION = 34.0
isl.FOG_COLOR = (0.36, 0.22, 0.14)
isl.FOG_DISTANCE = 9000
isl.SKY_SHADER = 'inferno_sky'
SKY_NAME = 'env/walker_inferno_sky'

Z0 = lay.BASE_Z
# WALKER_NAV=1: копия карты для навигации ботов (bspc, BSPC_CHECKSUM_FROM - контрольная сумма
# настоящей карты): поле ровное (неровности до 12 срезаны), без мелочи (зубцы, обводы арок,
# жаровни, крыша часовни, врата над C), арки - прямоугольные проёмы до пят, бровка провала и
# дальняя стена - простые призмы. Настоящая карта дала 23 500 областей AAS (у «Больших маяков»
# 9 600) и не уложилась в предел достижимостей bspc (AAS_MAX_REACHABILITYSIZE)
NAV = os.environ.get('WALKER_NAV') == '1'
STYLE = {        # стиль: (стены, верх и обводы)
    'stone': ('inf_stone', 'inf_trim'),
    'brick': ('inf_brick', 'inf_stone_dark'),
    'metal': ('inf_metal', 'inf_metal_dark'),
    'rock': ('inf_rock', 'inf_rock'),
}
# постройки отбрасывают игровые тени (как на других картах): их шейдеры - в списке теней
CASTER_TEXTURES = {'inf_stone', 'inf_stone_dark', 'inf_trim', 'inf_brick', 'inf_metal', 'inf_metal_dark',
                   'inf_hazard', 'inf_rust', 'inf_metal_stripe'}
isl.SHADOW_CASTER_SHADERS.update(CASTER_TEXTURES)
isl.LIGHTMAP_SAMPLE_SIZE.update({name: 8 for name in CASTER_TEXTURES})
isl.LIGHTMAP_SAMPLE_SIZE.update({'inf_rock': 12, 'inf_rock_dark': 12})

# рёбра построек и скал скруглены фасками, как бетон на «Островах» (isl.bevel_planes); у
# кирпича, металла и камня радиус до 6 (не больше трети тонкого размера)
isl.BEVEL_SHADERS.update(CASTER_TEXTURES | {'inf_rock', 'inf_rock_dark'})
isl.BEVEL_RADIUS = 6.0


# ================================================================ текстуры, небо, звук

original_make_textures = isl.make_textures


def make_textures():
    original_make_textures()            # площадки маяков, общий крупный рисунок и т. п.
    for name, image in itex.textures().items():
        isl.TEXTURES[name] = image
        if name in ('inf_moss', 'inf_ash', 'inf_scorch', 'inf_detail'):
            continue                    # только для рельефа
        isl.save_texture(f'textures/walker/{name}', image)
    for number, frame in enumerate(itex.fire_frames()):
        isl.save_texture(f'textures/walker/inf_fire{number + 1}', frame)
    # кость скелетов - материал моделей (v_bone)
    props.TILE['bone'] = 96
    make_lava_sound()
    make_fry_sound()


isl.make_textures = make_textures
isl.tex_detail = lambda seed: itex.detail(seed)


def sky_color(direction):
    """небо ада: бурые и оранжевые клубы дыма, тёмный зенит, у горизонта зарево и зубцы гор."""
    elevation = direction[..., 2]
    up = np.clip(elevation, 0, 1)
    zenith = np.array([46, 20, 14], float)
    middle = np.array([116, 58, 30], float)
    horizon = np.array([196, 104, 46], float)
    color = horizon[None, None] * (1 - np.clip(up * 3, 0, 1))[..., None] + middle * np.clip(up * 3, 0, 1)[..., None]
    color = color * (1 - np.clip(up * 1.4 - 0.4, 0, 1))[..., None] + zenith * np.clip(up * 1.4 - 0.4, 0, 1)[..., None]
    # клубы: сумма синусов по направлению (как облака на других картах, но плотнее и темнее)
    local = np.random.default_rng(9)
    cloud = np.zeros(direction.shape[:-1])
    for octave in range(6):
        frequency = 3.0 * 2 ** octave
        for _ in range(3):
            axis = local.normal(0, 1, 3)
            axis /= np.linalg.norm(axis)
            cloud += np.sin((direction @ axis) * frequency + local.random() * 6.28) / (1.7 ** octave)
    smoke = np.clip(cloud * 0.55 + 0.1, 0, 1)
    dark = np.clip(-cloud * 0.6, 0, 1)
    color = color * (1 - 0.45 * dark[..., None]) + np.array([232, 140, 66]) * (0.35 * smoke * (1 - up))[..., None]
    # горы на горизонте: зубчатый силуэт по азимуту, за ним зарево
    azimuth = np.arctan2(direction[..., 1], direction[..., 0])
    ridge = np.zeros_like(azimuth)
    for harmonic, amplitude in ((3, 0.018), (7, 0.012), (13, 0.009), (29, 0.006), (57, 0.004)):
        ridge += amplitude * np.abs(np.sin(azimuth * harmonic + harmonic * 1.7))
    ridge += 0.012
    mountain = elevation < ridge
    color = np.where(mountain[..., None], np.array([38, 22, 18]) * (1 + 2 * np.clip(elevation, 0, 1))[..., None], color)
    glow = np.exp(-np.clip(elevation - ridge, 0, 1) * 22) * (~mountain)
    color = color + np.array([120, 50, 10]) * glow[..., None] * 0.6
    color = np.where((elevation < 0)[..., None], np.array([40, 22, 16]), color)
    # тусклое солнце в дымке
    azimuth_sun, elevation_sun = math.radians(isl.SUN_AZIMUTH), math.radians(isl.SUN_ELEVATION)
    sun = np.array([math.cos(elevation_sun) * math.cos(azimuth_sun), math.cos(elevation_sun) * math.sin(azimuth_sun),
                    math.sin(elevation_sun)])
    closeness = np.clip(direction @ sun, 0, 1)
    color = color + np.array([255, 160, 90]) * (closeness ** 30 * 0.35 + closeness ** 900 * 1.2)[..., None]
    return np.clip(color, 0, 255)


def make_sky():
    """шесть граней куба 1024 x 1024"""
    size = 1024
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
        isl.save_texture(f'{SKY_NAME}_{suffix[texorder[axis]]}', image, quality=90)


isl.make_sky = make_sky


def make_lava_sound():
    """гул лавы (зацикленный, 6 с): низкий рокот и бульканье, sound/world/lava_loop.wav"""
    rate = 22050
    count = rate * 6
    random = np.random.default_rng(31)
    noise = random.normal(0, 1, count)
    spectrum = np.fft.rfft(noise)
    frequency = np.fft.rfftfreq(count, 1 / rate)
    rumble = np.fft.irfft(spectrum * (1 / np.maximum(frequency, 20)) * (frequency < 260), count)
    rumble /= np.abs(rumble).max()
    signal = rumble * 0.6
    time = np.arange(count) / rate
    for _ in range(70):                 # пузыри: короткий тон с падающей частотой
        start = random.random() * (6 - 0.3)
        pitch = random.uniform(70, 220)
        length = random.uniform(0.06, 0.18)
        local = (time - start)
        mask = (local >= 0) & (local < length)
        envelope = np.sin(np.pi * local[mask] / length) ** 2
        signal[mask] += 0.35 * envelope * np.sin(2 * np.pi * pitch * local[mask] * (1 - 0.6 * local[mask] / length))
    fade = int(rate * 0.2)              # сшивка концов
    signal[:fade] = signal[:fade] * np.linspace(0, 1, fade) + signal[-fade:] * np.linspace(1, 0, fade)
    signal = signal[:-fade]
    signal /= np.abs(signal).max()
    data = (signal * 0.8 * 32767).astype(np.int16)
    path = os.path.join(isl.DATA, 'sound', 'world', 'lava_loop.wav')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(data.tobytes())


def make_fry_sound():
    """шипение робота в лаве (зацикленное, 2 с): игра крутит sound/player/fry.wav, пока игрок в
    лаве (g_active.c G_SetClientSound); в общих данных его нет - кладётся в карту"""
    rate = 22050
    count = rate * 2
    random = np.random.default_rng(37)
    noise = random.normal(0, 1, count)
    spectrum = np.fft.rfft(noise)
    frequency = np.fft.rfftfreq(count, 1 / rate)
    hiss = np.fft.irfft(spectrum * ((frequency > 1800) & (frequency < 7500)), count)
    crackle = np.zeros(count)
    for _ in range(160):
        position = random.integers(0, count - 200)
        crackle[position:position + 60] += random.normal(0, 1, 60) * np.exp(-np.arange(60) / 12)
    signal = hiss / np.abs(hiss).max() * (0.7 + 0.3 * np.sin(np.arange(count) / rate * 2 * np.pi * 3)) + crackle * 0.5
    fade = int(rate * 0.1)
    signal[:fade] = signal[:fade] * np.linspace(0, 1, fade) + signal[-fade:] * np.linspace(1, 0, fade)
    signal = signal[:-fade]
    signal /= np.abs(signal).max()
    data = (signal * 0.6 * 32767).astype(np.int16)
    path = os.path.join(isl.DATA, 'sound', 'player', 'fry.wav')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(data.tobytes())


EXTRA_SHADERS = f"""textures/walker/inferno_sky
{{
	qer_editorimage {SKY_NAME}_up.tga
	surfaceparm sky
	surfaceparm noimpact
	surfaceparm nolightmap
	surfaceparm nomarks
	q3map_sun 1 0.62 0.42 165 {isl.SUN_AZIMUTH:g} {isl.SUN_ELEVATION:g}
	q3map_surfacelight 0
	skyparms {SKY_NAME} - -
}}
textures/walker/inf_lava
{{
	qer_editorimage textures/walker/inf_lava.tga
	surfaceparm lava
	surfaceparm noimpact
	surfaceparm nolightmap
	surfaceparm nomarks
	surfaceparm trans
	tessSize 128
	deformVertexes wave 160 sin 0 2 0 0.15
	{{
		map textures/walker/inf_lava.jpg
		rgbGen identity
		tcMod turb 0 0.04 0 0.04
		tcMod scroll 0.006 0.012
	}}
	{{
		map textures/walker/inf_lava_glow.jpg
		blendFunc GL_ONE GL_ONE
		rgbGen wave sin 0.45 0.25 0 0.18
		tcMod scroll -0.014 0.008
	}}
}}
textures/walker/inf_glow_red
{{
	qer_editorimage textures/walker/glow_red.tga
	surfaceparm nolightmap
	surfaceparm nomarks
	{{
		map textures/walker/glow_red.jpg
		rgbGen wave sin 0.7 0.3 0 0.6
	}}
}}
textures/walker/inf_fire
{{
	qer_editorimage textures/walker/inf_fire1.tga
	surfaceparm nolightmap
	surfaceparm nomarks
	surfaceparm nonsolid
	surfaceparm trans
	cull none
	deformVertexes autosprite2
	{{
		animMap 12 textures/walker/inf_fire1.jpg textures/walker/inf_fire2.jpg textures/walker/inf_fire3.jpg textures/walker/inf_fire4.jpg textures/walker/inf_fire5.jpg textures/walker/inf_fire6.jpg textures/walker/inf_fire7.jpg textures/walker/inf_fire8.jpg
		blendFunc GL_ONE GL_ONE
		rgbGen wave sin 0.9 0.1 0 1.7
	}}
}}
textures/walker/inf_halo
{{
	qer_editorimage textures/walker/inf_halo.tga
	surfaceparm nolightmap
	surfaceparm nomarks
	surfaceparm nonsolid
	surfaceparm trans
	cull none
	deformVertexes autosprite
	{{
		map textures/walker/inf_halo.jpg
		blendFunc GL_ONE GL_ONE
		rgbGen wave noise 0.75 0.2 0 7
	}}
}}
textures/walker/v_inf_coals
{{
	qer_editorimage textures/walker/inf_coals.tga
	surfaceparm nolightmap
	surfaceparm nomarks
	{{
		map textures/walker/inf_coals.jpg
		rgbGen wave noise 0.85 0.15 0 3
		tcMod scroll 0.01 0.02
	}}
}}
textures/walker/inf_brick
{{
	q3map_nosunshadow
	qer_editorimage textures/walker/inf_brick.tga
	q3map_lightmapsamplesize 8
	{{
		map $lightmap
		rgbGen identity
	}}
	{{
		map textures/walker/inf_brick.jpg
		blendFunc GL_DST_COLOR GL_ZERO
		rgbGen identity
	}}
	{{
		map textures/walker/macro.jpg
		blendFunc GL_DST_COLOR GL_SRC_COLOR
		tcGen vector ( 0.00042 0.00027 0 ) ( -0.00027 0.00042 0.00035 )
	}}
	{{
		map textures/walker/inf_brick_glow.jpg
		blendFunc GL_ONE GL_ONE
		rgbGen wave sin 0.75 0.25 0 0.23
	}}
}}
"""
mb.EXTRA_SHADERS = EXTRA_SHADERS
isl.EXTRA_DEFINED.update({'textures/walker/inferno_sky', 'textures/walker/inf_lava', 'textures/walker/inf_glow_red',
                          'textures/walker/inf_fire', 'textures/walker/inf_halo', 'textures/walker/inf_brick'})
original_vertex_lit_shaders = isl.vertex_lit_shaders


def vertex_lit_shaders():
    """угли жаровен светятся сами (свой шейдер в EXTRA_SHADERS): освещаемый вариант убирается"""
    import re
    text = original_vertex_lit_shaders()
    return re.sub(r'textures/walker/v_inf_coals\n\{.*?\n\}\n', '', text, flags=re.S)


isl.vertex_lit_shaders = vertex_lit_shaders


# ================================================================ рельеф

def height_map():
    """высоты сразу на сетке CELL (без сплайна: у бровки провала он давал волны). Поле почти
    ровное, под маяками и зонами появления ровно; на западе, севере и юге за границей поля
    холмы; на востоке провал: дно под лавой от бровки до дальней скалы, за ней подъём."""
    half = mb.HALF
    step = isl.CELL
    xs = np.arange(-half, half + 1, step, dtype=float)
    ys = np.arange(-half, half + 1, step, dtype=float)
    grid_x, grid_y = np.meshgrid(xs, ys)
    shape = grid_x.shape
    waves = isl.fft_noise(0, 2.0, 911, (shape[0] * 2, shape[1] * 2))[:shape[0], :shape[1]]
    bumps = isl.fft_noise(0, 1.4, 912, (shape[0] * 2, shape[1] * 2))[:shape[0], :shape[1]]
    height = Z0 + 7 * waves + 2 * bumps
    flats = [(x, y, lay.BEACON_RADIUS + 50, 140) for _, x, y in lay.BEACONS]
    flats += [(0, lay.SPAWN_Y, 520, 160), (0, -lay.SPAWN_Y, 520, 160)]
    for center_x, center_y, radius, falloff in flats:
        distance = np.hypot(grid_x - center_x, (grid_y - center_y) * (1.0 if radius < 300 else 2.4))
        weight = np.clip(1 - (distance - radius) / falloff, 0, 1)
        weight = weight * weight * (3 - 2 * weight)
        height = height * (1 - weight) + Z0 * weight
    # холмы за границей поля (запад, север, юг)
    outside = np.maximum(np.maximum(np.abs(grid_y), -grid_x) - lay.PLAY, 0)
    rise = np.clip((outside - 80) / (half - lay.PLAY - 160), 0, 1)
    hills = isl.fft_noise(0, 1.6, 913, (shape[0] * 2, shape[1] * 2))[:shape[0], :shape[1]]
    height += (300 + 90 * hills) * rise * rise * (3 - 2 * rise)
    # провал: от бровки (RIM) до дальней скалы - дно под лавой; бровка закрыта скальными глыбами
    # переход от земли (rim - 80) ко дну (rim + 18) - целиком под глыбами бровки (rim_rocks: от
    # rim - 84 до rim + 18..44); при шаге сетки 64 перед глыбами остаётся ложбинка не глубже 17
    rim = np.vectorize(lay.rim_x)(grid_y)
    share = np.clip((grid_x - (rim - 80)) / 98, 0, 1)
    in_canyon = (grid_x <= lay.FAR_CLIFF_X) & (np.abs(grid_y) < half - 200)
    height = np.where(in_canyon, height * (1 - share) + lay.LAVA_FLOOR * share, height)
    beyond = np.clip((grid_x - lay.FAR_CLIFF_X) / 260, 0, 1)
    height = np.where(grid_x > lay.FAR_CLIFF_X, lay.LAVA_FLOOR + (420 + 80 * hills - lay.LAVA_FLOOR) * beyond, height)
    ends = np.clip((np.abs(grid_y) - (half - 200)) / 160, 0, 1) * (grid_x > rim - step)
    height = np.where(ends > 0, height + (380 - height) * ends, height)
    if NAV:
        field = (np.abs(height - Z0) < 12) & (grid_x < rim - 80)
        height = np.where(field, Z0, height)
        height = np.round(height / 8) * 8
    height = np.round(height * 4) / 4
    return xs, ys, height


isl.height_map = height_map


def terrain_shader(points):
    a, b, c = [np.array(point, dtype=float) for point in points]
    normal = np.cross(b - a, c - a)
    normal /= np.linalg.norm(normal)
    if abs(normal[2]) < 0.72:
        return 'inf_rock' if (a[2] + b[2] + c[2]) / 3 > 0 else 'inf_rock_dark'
    return mb.TERRAIN


isl.terrain_shader = terrain_shader


def inferno_colormap():
    """тёмный мох и бурая выжженная земля пятнами, у края лавы почерневшая полоса, на склонах
    и холмах скала; дно провала (под лавой) - тёмное."""
    from scipy.ndimage import gaussian_filter
    size = isl.COLORMAP_SIZE
    span = 2 * mb.HALF
    pixel = span / size
    coords_x = -mb.HALF + (np.arange(size) + 0.5) * pixel
    coords_y = mb.HALF - (np.arange(size) + 0.5) * pixel
    world_x, world_y = np.meshgrid(coords_x, coords_y)
    height = isl.terrain_height_at(world_x, world_y)

    def noise(beta, seed):
        return isl.fft_noise(0, beta, seed, (size, size))

    variety = isl.normalize(noise(1.7, 931))
    patches = isl.normalize(noise(1.2, 932))
    jitter = noise(1.6, 933)
    moss = isl.sample_tiled(isl.TEXTURES['inf_moss'], world_x, world_y, 192, pixel)
    ash = isl.sample_tiled(isl.TEXTURES['inf_ash'], world_x + 51, world_y - 33, 192, pixel)
    scorch = isl.sample_tiled(isl.TEXTURES['inf_scorch'], world_x, world_y, 160, pixel)
    rock = isl.sample_tiled(isl.TEXTURES['inf_rock'], world_x, world_y, 256, pixel)

    def mix(base, other, weight):
        return base * (1 - weight[..., None]) + other * weight[..., None]

    color = mix(moss, ash, isl.soft(0.42, 0.62, variety))
    color = mix(color, ash * 1.08, 0.6 * isl.soft(0.7, 0.85, patches))
    # к востоку (к лаве) мха меньше, земля суше и темнее
    rim = np.vectorize(lay.rim_x)(world_y[:, 0])[:, None]
    to_rim = rim - world_x
    color = mix(color, ash * 0.9, isl.soft(700, 250, to_rim) * 0.7)
    color = mix(color, scorch, isl.soft(170 + 40 * jitter, 30, to_rim))
    # холмы за полем и дно провала
    color = mix(color, rock, isl.soft(70, 200, height - Z0 + 30 * jitter))
    color = mix(color, scorch * 0.6, isl.soft(Z0 - 40, Z0 - 90, height))
    color *= (0.92 + 0.1 * isl.normalize(gaussian_filter(jitter, 3)))[..., None]
    return isl.to_image(color)


isl.make_colormap = inferno_colormap


# ================================================================ браши

def axes(a, b):
    """единичный вектор вдоль a->b, нормаль (влево) и длина"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    along = np.array([dx / length, dy / length])
    normal = np.array([-along[1], along[0]])
    return along, normal, length


def profile_prism(origin, along, normal, profile, half_thickness, face, side=None, caster=True, level=props.CASTER_BOTH,
                  bevel=0.0, flat_edges=()):
    """выпуклый браш: многоугольник profile [(u, z)] в вертикальной плоскости (u - вдоль along от
    origin), вытянутый по normal на +-half_thickness. face - лицевые грани, side - торцы и верх.
    bevel - радиус фаски рёбер (isl.bevel_planes, как бетон «Островов»): рёбра лицевых граней с
    торцами и рёбра между торцами; flat_edges - номера рёбер профиля без фаски (стык с соседним
    брашем, низ в земле)."""
    side = side or face
    origin = np.array(origin, float)

    def point(u, z, w):
        xy = origin + along * u + normal * w
        return (float(xy[0]), float(xy[1]), float(z))

    brush = isl.Brush(True)
    p0, p1, p2 = profile[0], profile[1], profile[2]
    brush.face([point(*p0, half_thickness), point(*p1, half_thickness), point(*p2, half_thickness)], isl.tex(face))
    brush.face([point(*p0, -half_thickness), point(*p1, -half_thickness), point(*p2, -half_thickness)], isl.tex(face))
    count = len(profile)
    center_u = sum(p[0] for p in profile) / count
    center_z = sum(p[1] for p in profile) / count
    side_normals = []
    for index in range(count):
        first, second = profile[index], profile[(index + 1) % count]
        brush.face([point(*first, half_thickness), point(*second, half_thickness), point(*first, -half_thickness)],
                   isl.tex(side))
        # нормаль торца наружу (в плоскости профиля)
        du, dz = second[0] - first[0], second[1] - first[1]
        outward = np.array([dz, -du], float)
        middle = np.array([(first[0] + second[0]) / 2 - center_u, (first[1] + second[1]) / 2 - center_z])
        if np.dot(outward, middle) < 0:
            outward = -outward
        outward /= np.linalg.norm(outward) + 1e-9
        side_normals.append(np.array([*(along * outward[0]), outward[1]]))
    if bevel > 0:
        thickness = 2 * half_thickness
        lengths = [math.hypot(profile[(i + 1) % count][0] - profile[i][0], profile[(i + 1) % count][1] - profile[i][1])
                   for i in range(count)]
        radius = min(bevel, thickness / 3, min(lengths) / 3)
        front = np.array([*normal, 0.0])
        for index in range(count):
            if index in flat_edges:
                continue
            first = profile[index]
            for sign in (1, -1):
                for planes in isl.bevel_planes(front * sign, side_normals[index], point(*first, sign * half_thickness),
                                               radius):
                    brush.face(planes, isl.tex(side))
        for index in range(count):
            previous = (index - 1) % count
            if index in flat_edges or previous in flat_edges:
                continue
            for planes in isl.bevel_planes(side_normals[previous], side_normals[index], point(*profile[index], 0), radius):
                brush.face(planes, isl.tex(side))
    isl.BRUSHES.append((brush, point(center_u, center_z, 0)))
    if caster:
        props.caster([point(u, z, w) for u, z in profile for w in (-half_thickness, half_thickness)], level)


def frustum(x, y, radius_bottom, radius_top, z0, z1, side, top, sides=16, caster=True):
    """усечённый конус, грани прямые (у isl.add_frustum верх повёрнут на полшага - для ярусов не
    годится)."""
    brush = isl.Brush(True)
    angles = [2 * math.pi * k / sides for k in range(sides)]
    bottom_ring = [(x + radius_bottom * math.cos(a), y + radius_bottom * math.sin(a)) for a in angles]
    top_ring = [(x + radius_top * math.cos(a), y + radius_top * math.sin(a)) for a in angles]
    brush.face([(0, 0, z1), (1, 0, z1), (0, 1, z1)], isl.tex(top))
    brush.face([(0, 0, z0), (1, 0, z0), (0, 1, z0)], isl.tex(isl.CAULK))
    for index in range(sides):
        following = (index + 1) % sides
        brush.face([(*bottom_ring[index], z0), (*bottom_ring[following], z0), (*top_ring[index], z1)], isl.tex(side))
    isl.BRUSHES.append((brush, (x, y, (z0 + z1) / 2)))
    if caster and isl.is_caster(top, side):
        props.caster([(px, py, z0) for px, py in bottom_ring] + [(px, py, z1) for px, py in top_ring])


def rounded_cylinder(x, y, radius_bottom, radius_top, z0, z1, side, top, sides=16, rounding=4.0, caster_level=None):
    """усечённый конус со скруглённой верхней кромкой (два кольца-фаски по четверти окружности)."""
    rounding = min(rounding, (z1 - z0) / 3, radius_top / 3)
    frustum(x, y, radius_bottom, radius_top, z0, z1 - rounding, side, top, sides)
    previous_radius, previous_z = radius_top, z1 - rounding
    for step in (1, 2):
        angle = math.pi / 4 * step
        ring_radius = radius_top - rounding * (1 - math.cos(angle))
        ring_z = z1 - rounding + rounding * math.sin(angle)
        frustum(x, y, previous_radius, ring_radius, previous_z, ring_z, side, top, sides, caster=False)
        previous_radius, previous_z = ring_radius, ring_z


def wall_base(a, b, thick):
    along, normal, length = axes(a, b)
    corners = [np.array(a) + normal * thick / 2, np.array(b) + normal * thick / 2,
               np.array(a) - normal * thick / 2, np.array(b) - normal * thick / 2]
    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]
    return isl.ground_min(min(xs), min(ys), max(xs), max(ys)) - 4


def build_wall(data, seed):
    """стена с проёмами: сплошные куски (у разрушенных - рваный верх), над проёмами арки
    (камень, кирпич: полукруглые с обводом из тёсаного камня) или перемычки (металл: ворота с
    полосами предупреждения по краю); у каменных - карниз и зубцы."""
    random = np.random.default_rng(seed)
    a, b = data['a'], data['b']
    along, normal, length = axes(a, b)
    thick = data['thick']
    half = thick / 2
    style = data['style']
    face, trim = STYLE[style]
    base = wall_base(a, b, thick)
    broken = data.get('broken')
    _, pieces, cuts = lay.wall_segments(data)
    # верх целой стены один по всей длине: не ниже замков арок с запасом
    top = max([Z0 + data['height']] + [Z0 + opening + 14 for _, _, opening in cuts])
    # высота над каждым проёмом: замок арки + запас
    for (t0, t1), index in zip(pieces, range(len(pieces))):
        u0, u1 = t0 * length, t1 * length
        if u1 - u0 < 1:
            continue
        chunks = [(u0, u1, top)]
        if broken:
            chunks = []
            count = max(1, int(round((u1 - u0) / 34)))
            for number in range(count):
                c0 = u0 + (u1 - u0) * number / count
                c1 = u0 + (u1 - u0) * (number + 1) / count
                # куски у проёмов держат арку: не ниже её замка
                near_arch = any(abs(c0 - t * length) < 2 or abs(c1 - t * length) < 2 for cut in cuts for t in cut[:2])
                level = top if near_arch else Z0 + data['height'] * random.uniform(broken, 1.0)
                chunks.append((c0, c1, level))
        for c0, c1, level in chunks:
            # кусок стены: фаски на всех рёбрах, кроме нижнего (в земле); у разрушенной стены куски
            # разной высоты - между ними остаются скруглённые щели, как между отдельными блоками
            profile_prism(a, along, normal, [(c0, base), (c1, base), (c1, level), (c0, level)], half, face, trim,
                          bevel=0 if NAV else 5, flat_edges=(0,))
    if not broken and not NAV:
        # венец по всей длине (закрывает верхние рёбра кусков и заполнений над арками)
        cap = {'stone': (trim, half + 4, 9, 3), 'brick': ('inf_stone_dark', half + 3, 10, 3),
               'metal': ('inf_metal_dark', half + 2, 6, 2)}[style]
        profile_prism(a, along, normal, [(-2, top), (length + 2, top), (length + 2, top + cap[2]), (-2, top + cap[2])],
                      cap[1], cap[0], cap[0], level=props.CASTER_FULL, bevel=cap[3])
        if style == 'stone':
            position = 6.0
            while position + 18 <= length - 4:          # зубцы
                profile_prism(a, along, normal, [(position, top + 9), (position + 18, top + 9), (position + 18, top + 27),
                                                 (position, top + 27)], half, face, trim, level=props.CASTER_FULL,
                              bevel=3, flat_edges=(0,))
                position += 40
    for t0, t1, opening in cuts:
        u0, u1 = t0 * length, t1 * length
        width = u1 - u0
        apex = Z0 + opening
        local_top = top if not broken else max(Z0 + data['height'], apex + 14)
        if NAV:
            lintel = apex if style == 'metal' else apex - width / 2
            profile_prism(a, along, normal, [(u0, lintel), (u1, lintel), (u1, local_top), (u0, local_top)], half,
                          face, trim, caster=False)
            continue
        if style == 'metal':
            # перемычка и рама с полосами предупреждения
            profile_prism(a, along, normal, [(u0, apex), (u1, apex), (u1, local_top), (u0, local_top)], half, face, trim)
            for j0, j1 in ((u0, u0 + 8), (u1 - 8, u1)):
                profile_prism(a, along, normal, [(j0, base), (j1, base), (j1, apex), (j0, apex)], half + 3, 'inf_hazard',
                              'inf_hazard', level=props.CASTER_FULL, bevel=2, flat_edges=(0,))
            profile_prism(a, along, normal, [(u0, apex - 8), (u1, apex - 8), (u1, apex), (u0, apex)], half + 3,
                          'inf_hazard', 'inf_hazard', level=props.CASTER_FULL, bevel=2)
            continue
        radius = width / 2
        center = (u0 + u1) / 2
        spring = apex - radius
        ring = 9
        segments = 10
        angles = np.linspace(math.pi, 0, segments + 1)
        for k in range(segments):
            first, second = angles[k], angles[k + 1]
            inner = [(center + radius * math.cos(angle), spring + radius * math.sin(angle)) for angle in (first, second)]
            outer = [(center + (radius + ring) * math.cos(angle), spring + (radius + ring) * math.sin(angle))
                     for angle in (first, second)]
            # обвод арки (выступает на 3 из стены)
            profile_prism(a, along, normal, [inner[0], outer[0], outer[1], inner[1]], half + 3, trim, trim,
                          level=props.CASTER_FULL, bevel=2)
            # заполнение над обводом до верха стены
            profile = [outer[0], (outer[0][0], local_top), (outer[1][0], local_top), outer[1]]
            if abs(outer[1][0] - outer[0][0]) > 0.5:
                if outer[1][0] < outer[0][0]:
                    profile = profile[::-1]
                profile_prism(a, along, normal, profile, half, face, trim)
        # столбы под пятами арки (до пят): по бокам проёма, если кусок стены рядом ниже
        for u_side, direction in ((u0, -1), (u1, 1)):
            outer_u = u_side + direction * ring
            pair = sorted((u_side, outer_u))
            profile_prism(a, along, normal, [(pair[0], base), (pair[1], base), (pair[1], spring), (pair[0], spring)],
                          half + 3, trim, trim, level=props.CASTER_FULL, bevel=2, flat_edges=(0,))


def build_box(data, seed):
    random = np.random.default_rng(seed)
    name = data['name']
    points = data['points']
    style = data['style']
    face, trim = STYLE[style]
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    base = isl.ground_min(min(xs), min(ys), max(xs), max(ys)) - 4
    top = Z0 + data['height']
    polygon = list(points)
    area = sum(polygon[i][0] * polygon[(i + 1) % len(polygon)][1] - polygon[(i + 1) % len(polygon)][0] * polygon[i][1]
               for i in range(len(polygon)))
    if area < 0:
        polygon.reverse()
    if name.startswith('drum'):
        # упавший барабан колонны: лежащий цилиндр вдоль длинной стороны
        edges = [(polygon[i], polygon[(i + 1) % len(polygon)]) for i in range(len(polygon))]
        longest = max(edges, key=lambda edge: math.hypot(edge[1][0] - edge[0][0], edge[1][1] - edge[0][1]))
        direction = np.array(longest[1], float) - np.array(longest[0], float)
        direction /= np.linalg.norm(direction)
        center = np.mean(np.array(polygon), axis=0)
        span = max(abs(np.dot(np.array(p) - center, direction)) for p in polygon)
        radius = data['height'] / 2
        across = np.array([-direction[1], direction[0]])
        circle = [(radius * math.cos(2 * math.pi * k / 16), Z0 - 6 + radius + radius * math.sin(2 * math.pi * k / 16))
                  for k in range(16)]
        profile_prism(tuple(center), across, direction, circle, span, 'inf_trim', 'inf_stone', bevel=0 if NAV else 5)
        return
    if style == 'rock' and NAV:
        isl.add_prism(convex_hull(polygon), base, top, 'inf_rock', 'inf_rock', isl.CAULK, True)
        return
    if style == 'rock':
        # глыба: два-три куска с неровными краями, верхний меньше
        for layer, (shrink, z0, z1) in enumerate(((1.0, base, top - 30), (0.72, top - 34, top), (0.4, top - 4, top + 18))):
            center = np.mean(np.array(polygon), axis=0)
            jittered = []
            for k, p in enumerate(polygon):
                q = center + (np.array(p) - center) * shrink * random.uniform(0.85, 1.05)
                jittered.append(tuple(q))
                nxt = np.array(polygon[(k + 1) % len(polygon)])
                mid = center + ((np.array(p) + nxt) / 2 - center) * shrink * random.uniform(0.95, 1.12)
                jittered.append(tuple(mid))
            hull = convex_hull(jittered)
            if layer == 2 and random.random() < 0.5:
                continue
            isl.add_prism(hull, z0, z1, 'inf_rock', 'inf_rock', isl.CAULK, True)
        return
    if style == 'metal':
        # корпус, полоса предупреждения внизу, крыша темнее
        isl.add_prism(polygon, base, Z0 + 14, 'inf_hazard', 'inf_hazard', isl.CAULK, True)
        inner = shrink_polygon(polygon, 3)
        isl.add_prism(inner, Z0 + 14, top, 'inf_metal_dark', face, isl.CAULK, True)
        return
    isl.add_prism(polygon, base, top, trim, face, isl.CAULK, True)
    if NAV:
        return
    if name == 'chapel_e':
        # двускатная крыша часовни (два браша)
        center = np.mean(np.array(polygon), axis=0)
        longest = max(range(len(polygon)), key=lambda i: math.hypot(polygon[(i + 1) % len(polygon)][0] - polygon[i][0],
                                                                    polygon[(i + 1) % len(polygon)][1] - polygon[i][1]))
        p0, p1 = np.array(polygon[longest]), np.array(polygon[(longest + 1) % len(polygon)])
        along = (p1 - p0) / np.linalg.norm(p1 - p0)
        across = np.array([-along[1], along[0]])
        half_width = max(abs(np.dot(np.array(p) - center, across)) for p in polygon) + 6
        half_length = max(abs(np.dot(np.array(p) - center, along)) for p in polygon) + 6
        roof = [(-half_width, top), (half_width, top), (0, top + 70)]
        profile_prism(tuple(center), across, along, roof, half_length, 'inf_stone_dark', 'inf_stone_dark', bevel=3,
                      flat_edges=(0,))
    elif style in ('stone', 'brick'):
        # карниз
        isl.add_prism(grow_polygon(polygon, 5), top, top + 8, trim, trim, isl.CAULK, True)


def convex_hull(points):
    points = sorted(set((round(p[0], 2), round(p[1], 2)) for p in points))
    if len(points) <= 2:
        return points

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def shrink_polygon(polygon, amount):
    center = np.mean(np.array(polygon), axis=0)
    out = []
    for p in polygon:
        vector = np.array(p) - center
        distance = np.linalg.norm(vector)
        out.append(tuple(center + vector * max(0.1, (distance - amount) / distance)))
    return out


def grow_polygon(polygon, amount):
    return shrink_polygon(polygon, -amount)


def build_pillar(data, seed):
    x, y, radius, height = data['x'], data['y'], data['radius'], data['height']
    base = isl.ground_min(x - radius, y - radius, x + radius, y + radius) - 4
    top = Z0 + height
    if data['style'] == 'metal':
        # мачта: восьмигранник, сужается; наверху мигающий красный огонь
        isl.add_frustum(x, y, radius, radius * 0.45, base, top, 'inf_metal_dark', 'inf_metal_dark', sides=8)
        isl.add_frustum(x, y, radius * 0.6, radius * 0.6, top, top + 10, 'inf_glow_red', 'inf_glow_red', sides=8)
        return
    if NAV:
        isl.add_frustum(x, y, radius + 14, radius + 14, base, top, 'inf_stone', 'inf_stone', sides=8)
        return
    # колонна: плинт со скруглённой кромкой, ствол (20 граней, чуть сужается), валик, капитель
    # раструбом, плита с фасками
    rounded_cylinder(x, y, radius + 16, radius + 13, base, Z0 + 20, 'inf_trim', 'inf_trim', 20, 5)
    frustum(x, y, radius, radius * 0.9, Z0 + 20, top - 30, 'inf_stone', 'inf_trim', 20)
    rounded_cylinder(x, y, radius * 0.9 + 4, radius * 0.9 + 4, top - 32, top - 26, 'inf_trim', 'inf_trim', 20, 2)
    frustum(x, y, radius * 0.9, radius + 12, top - 26, top - 10, 'inf_trim', 'inf_trim', 20)
    isl.add_prism(isl.polygon_regular(x, y, radius + 18, 4, math.pi / 4), top - 10, top, 'inf_trim', 'inf_trim',
                  isl.CAULK, True)


def build_tank(data, seed):
    x, y, radius, height = data['x'], data['y'], data['radius'], data['height']
    base = isl.ground_min(x - radius, y - radius, x + radius, y + radius) - 4
    top = Z0 + height
    if NAV:
        isl.add_frustum(x, y, radius, radius, base, top, 'inf_rust', 'inf_rust', sides=12)
        return
    rounded_cylinder(x, y, radius, radius, base, top - 14, 'inf_rust', 'inf_rust', 24, 6)
    rounded_cylinder(x, y, radius * 0.94, radius * 0.6, top - 16, top, 'inf_metal_dark', 'inf_metal_dark', 24, 4)
    for level in (Z0 + 30, top - 44):       # обручи
        rounded_cylinder(x, y, radius + 3, radius + 3, level, level + 7, 'inf_metal_dark', 'inf_metal_dark', 24, 2)


def gate_arch():
    """врата над маяком C: арка между колоннами gate_pillar_w и gate_pillar_e (над ними)."""
    _, west = lay.element('gate_pillar_w')
    _, east = lay.element('gate_pillar_e')
    a = (west['x'], west['y'])
    b = (east['x'], east['y'])
    along, normal, length = axes(a, b)
    inner0 = west['radius'] + 6
    inner1 = length - east['radius'] - 6
    radius = (inner1 - inner0) / 2
    center = (inner0 + inner1) / 2
    spring = Z0 + west['height'] - 16
    ring = 18
    top = spring + radius + ring + 34
    half = 32
    # над колоннами - блоки до верха
    for u0, u1 in ((-west['radius'] - 16, inner0), (inner1, length + east['radius'] + 16)):
        profile_prism(a, along, normal, [(u0, spring - 20), (u1, spring - 20), (u1, top), (u0, top)], half + 6,
                      'inf_stone', 'inf_trim', bevel=5)
    angles = np.linspace(math.pi, 0, 17)
    for k in range(16):
        first, second = angles[k], angles[k + 1]
        inner = [(center + radius * math.cos(angle), spring + radius * math.sin(angle)) for angle in (first, second)]
        outer = [(center + (radius + ring) * math.cos(angle), spring + (radius + ring) * math.sin(angle))
                 for angle in (first, second)]
        profile_prism(a, along, normal, [inner[0], outer[0], outer[1], inner[1]], half + 4, 'inf_trim', 'inf_trim',
                      bevel=3)
        profile = [outer[0], (outer[0][0], top), (outer[1][0], top), outer[1]]
        if outer[1][0] < outer[0][0]:
            profile = profile[::-1]
        profile_prism(a, along, normal, profile, half, 'inf_brick', 'inf_trim')
    profile_prism(a, along, normal, [(-west['radius'] - 20, top), (length + east['radius'] + 20, top),
                                     (length + east['radius'] + 20, top + 12), (-west['radius'] - 20, top + 12)],
                  half + 8, 'inf_trim', 'inf_trim', bevel=4)


# ================================================================ провал и лава

def rim_rocks():
    """бровка провала: глыбы вдоль RIM от внутренней линии (rim - 84) до края (rim + 18..44),
    верх на уровне земли (±, ниже шага робота), стенка вниз до дна под лавой."""
    random = np.random.default_rng(951)
    y = lay.HALF - 220
    bottom = lay.LAVA_FLOOR - 12
    if NAV:
        for (x0, y0), (x1, y1) in zip(lay.RIM, lay.RIM[1:]):
            y0c, y1c = max(min(y0, lay.HALF - 220), -lay.HALF + 220), max(min(y1, lay.HALF - 220), -lay.HALF + 220)
            if abs(y0c - y1c) < 1:
                continue
            polygon = convex_hull([(lay.rim_x(y0c) - 84, y0c), (lay.rim_x(y1c) - 84, y1c),
                                   (lay.rim_x(y1c) + 30, y1c), (lay.rim_x(y0c) + 30, y0c)])
            isl.add_prism(polygon, bottom, Z0, 'inf_rock', 'inf_rock', isl.CAULK, True)
        return
    while y > -lay.HALF + 220:
        step = random.uniform(52, 84)
        y0, y1 = y, y - step
        x0_in, x1_in = lay.rim_x(y0) - 84, lay.rim_x(y1) - 84
        x0_out = lay.rim_x(y0) + random.uniform(18, 44)
        x1_out = lay.rim_x(y1) + random.uniform(18, 44)
        xm_out = lay.rim_x((y0 + y1) / 2) + random.uniform(26, 56)
        polygon = convex_hull([(x0_in, y0 + 6), (x1_in, y1 - 6), (x1_out, y1 - 4), (xm_out, (y0 + y1) / 2),
                               (x0_out, y0 + 4)])
        ground_here = max(isl.ground(lay.rim_x(y0) - 90, y0), isl.ground(lay.rim_x(y1) - 90, y1))
        top = ground_here + random.uniform(-2, 8)
        isl.add_prism(polygon, bottom, top, 'inf_rock', 'inf_rock', isl.CAULK, True)
        # уступы на стенке (ниже края, наружу): неровная скала
        if random.random() < 0.6:
            ledge = convex_hull([(x0_out - 30, y0), (x1_out - 30, y1), (x1_out + random.uniform(8, 26), y1 + 6),
                                 (x0_out + random.uniform(8, 26), y0 - 6)])
            isl.add_prism(ledge, bottom, lay.LAVA_Z + random.uniform(10, 50), 'inf_rock_dark', 'inf_rock_dark',
                          isl.CAULK, True)
        y = y1


def far_cliff():
    """дальняя (восточная) стена провала: высокие глыбы и закрытые концы провала на севере и юге."""
    random = np.random.default_rng(953)
    bottom = lay.LAVA_FLOOR - 12
    if NAV:
        isl.add_box(lay.FAR_CLIFF_X - 40, -lay.HALF + 140, bottom, lay.FAR_CLIFF_X + 220, lay.HALF - 140, 300, 'inf_rock')
        for sign in (1, -1):
            y_wall = sign * (lay.HALF - 210)
            isl.add_box(min(x for x, _ in lay.RIM) - 120, y_wall, bottom, lay.FAR_CLIFF_X + 60, y_wall + sign * 220,
                        300, 'inf_rock')
        return
    y = lay.HALF - 140
    while y > -lay.HALF + 140:
        step = random.uniform(70, 130)
        y0, y1 = y, y - step
        inner = lay.FAR_CLIFF_X - random.uniform(0, 90)
        points = [(inner, y0 + random.uniform(-8, 8)), (inner - random.uniform(10, 40), (y0 + y1) / 2),
                  (inner + random.uniform(-20, 20), y1), (lay.FAR_CLIFF_X + 240, y1), (lay.FAR_CLIFF_X + 240, y0)]
        first = random.uniform(140, 300)
        isl.add_prism(convex_hull(points), bottom, first, 'inf_rock', 'inf_rock', isl.CAULK, True)
        if random.random() < 0.55:           # уступ: следующий ярус отступает от края
            back = inner + random.uniform(40, 110)
            upper = [(back, y0 - 6), (back + random.uniform(-15, 15), y1 + 6), (lay.FAR_CLIFF_X + 230, y1 + 4),
                     (lay.FAR_CLIFF_X + 230, y0 - 4)]
            isl.add_prism(convex_hull(upper), first - 10, first + random.uniform(70, 180), 'inf_rock', 'inf_rock',
                          isl.CAULK, True)
        if random.random() < 0.18:           # скальный шпиль у края
            spire_x = inner + random.uniform(20, 60)
            spire_y = (y0 + y1) / 2
            isl.add_frustum(spire_x, spire_y, random.uniform(34, 52), random.uniform(6, 14), bottom,
                            first + random.uniform(180, 320), 'inf_rock_dark', 'inf_rock_dark',
                            sides=random.choice((5, 6, 7)), twist=random.uniform(0, 1))
        y = y1
    for sign in (1, -1):
        y_wall = sign * (lay.HALF - 210)
        x = lay.rim_x(y_wall) - 80
        while x < lay.FAR_CLIFF_X + 60:
            step = random.uniform(80, 130)
            polygon = convex_hull([(x, y_wall), (x + step, y_wall + random.uniform(-15, 15)),
                                   (x + step, y_wall + sign * 220), (x, y_wall + sign * 220)])
            isl.add_prism(polygon, bottom, random.uniform(240, 380), 'inf_rock', 'inf_rock', isl.CAULK, True)
            x += step


def lava():
    """лава одним объёмом по всему провалу: от дна до LAVA_Z (под бровкой она внутри скал и
    рельефа, там её поверхности отбрасываются)."""
    x0 = min(x for x, _ in lay.RIM) - 120
    isl.add_box(x0, -lay.HALF + 150, lay.LAVA_FLOOR - 8, lay.FAR_CLIFF_X + 40, lay.HALF - 150, lay.LAVA_Z,
                'inf_lava', 'inf_lava', 'inf_lava')


# ================================================================ жаровни

BRAZIERS = [(-1290, 1290), (-930, 1290), (800, 1300), (1110, 1000), (-640, 700), (-360, 580),
            (-1260, -1290), (-900, -1300), (790, -1330), (1120, -1000), (-570, -700), (-360, -700),
            (-290, 180), (50, -180)]
LIGHT_ENTITIES = []


def brazier(x, y, number):
    """жаровня: модель (каменное основание с тягами, ствол с валиками, железная чаша с ободом,
    тлеющие угли), коллизия - невидимый конус, пламя - кадры на autosprite2 (поворачивается к
    камере вокруг вертикали) и мягкое свечение вокруг, точечный свет q3map."""
    ground = isl.ground_min(x - 20, y - 20, x + 20, y + 20) - 2
    mesh = props.Mesh()
    center = (x, y, ground)
    props.lathe(mesh, 'inf_stone_dark', center, [(14.0, 9), (17.0, 7.5), (19.0, 5), (20.0, 2), (20.0, 0)],
                sides=24, cap_top=True, cast=False)
    props.lathe(mesh, 'inf_trim', center, [(7.0, 30), (8.5, 28.5), (8.5, 26.5), (6.5, 25), (6.2, 15), (8.0, 13),
                                           (8.0, 11), (11.0, 9.5), (12.0, 9)], sides=24, cast=False)
    # чаша: наружная сторона от ножки к ободу, обод с закруглением, внутренняя сторона до углей
    props.lathe(mesh, 'inf_rust', center, [(16.0, 41.5), (24.0, 41.5), (25.5, 40.5), (25.5, 38.5), (23.0, 36),
                                           (17.0, 32), (10.0, 29.5), (7.0, 29.5)], sides=24, cast=False)
    props.lathe(mesh, 'inf_coals', center, [(0.0, 38.5), (16.0, 38.5), (17.0, 41.5)], sides=24, cast=False)
    for step in range(3):                       # три когтистые опоры под чашей
        angle = 2 * math.pi * step / 3 + 0.4
        outward = np.array([math.cos(angle), math.sin(angle), 0.0])
        points = [np.array(center) + outward * radius + np.array([0, 0, height])
                  for radius, height in ((8, 26), (15, 30), (21, 35), (23, 37.5))]
        for first, second in zip(points, points[1:]):
            props.cylinder(mesh, 'inf_metal_dark', first, second, 1.6, sides=6, caps=False)
    props.add_prop(f'brazier_{number}', mesh)
    props.caster([(x + 20 * math.cos(a), y + 20 * math.sin(a), ground) for a in np.linspace(0, 6.28, 9)]
                 + [(x + 25 * math.cos(a), y + 25 * math.sin(a), ground + 42) for a in np.linspace(0, 6.28, 9)],
                 props.CASTER_FULL)
    isl.add_frustum(x, y, 20, 24, ground - 4, ground + 42, 'clip_solid', 'clip_solid', sides=8)
    # пламя: кадр 256 x 512 на 30 x 60 единиц, основание у углей
    brush = isl.Brush(True)
    half = 15
    z0, z1 = ground + 37, ground + 97
    scale = 30 / 256
    shift = ((-(x - half) / scale) % 256, (z1 / scale) % 512)
    brush.face([(x - half, y - 0.5, z0), (x + half, y - 0.5, z0), (x + half, y - 0.5, z1)], 'walker/inf_fire', shift, scale)
    for points in ([(x + half, y + 0.5, z0), (x - half, y + 0.5, z0), (x - half, y + 0.5, z1)],
                   [(x - half, y, z0), (x - half, y + 1, z0), (x - half, y, z1)],
                   [(x + half, y, z0), (x + half, y + 1, z0), (x + half, y, z1)],
                   [(0, 0, z0), (1, 0, z0), (0, 1, z0)], [(0, 0, z1), (1, 0, z1), (0, 1, z1)]):
        brush.face(points, isl.CAULK)
    isl.BRUSHES.append((brush, (x, y, (z0 + z1) / 2)))
    # свечение: квадрат 64 x 64 (autosprite - всегда к камере)
    glow = isl.Brush(True)
    size = 32
    zc = ground + 58
    glow_scale = 64 / 128
    glow_shift = ((-(x - size) / glow_scale) % 128, ((zc + size) / glow_scale) % 128)
    glow.face([(x - size, y - 0.5, zc - size), (x + size, y - 0.5, zc - size), (x + size, y - 0.5, zc + size)],
              'walker/inf_halo', glow_shift, glow_scale)
    for points in ([(x + size, y + 0.5, zc - size), (x - size, y + 0.5, zc - size), (x - size, y + 0.5, zc + size)],
                   [(x - size, y, zc), (x - size, y + 1, zc), (x - size, y, zc + 1)],
                   [(x + size, y, zc), (x + size, y + 1, zc), (x + size, y, zc + 1)],
                   [(0, 0, zc - size), (1, 0, zc - size), (0, 1, zc - size)],
                   [(0, 0, zc + size), (1, 0, zc + size), (0, 1, zc + size)]):
        glow.face(points, isl.CAULK)
    isl.BRUSHES.append((glow, (x, y, zc)))
    LIGHT_ENTITIES.append({'classname': 'light', 'origin': f'{x} {y} {int(ground + 80)}', 'light': '460',
                           '_color': '1 0.55 0.2'})


# ================================================================ расстановка

def layout():
    pads = {}
    for letter, x, y in lay.BEACONS:
        pads[letter] = (x, y, mb.beacon_pad(letter, x, y))
    for number, (kind, data) in enumerate(lay.ELEMENTS):
        seed = 6000 + number * 17
        if kind == 'wall':
            build_wall(data, seed)
        elif kind == 'box':
            build_box(data, seed)
        elif kind == 'pillar':
            build_pillar(data, seed)
        elif kind == 'tank':
            build_tank(data, seed)
    if not NAV:
        gate_arch()
    rim_rocks()
    far_cliff()
    lava()
    if not NAV:
        for number, (x, y) in enumerate(BRAZIERS):
            brazier(x, y, number)
    skeleton.place_all(isl, props, lay, models=not NAV)
    return pads


def levelshot():
    """план сверху для меню: цветовая карта, постройки, лава, маяки, появление"""
    size = 512
    colormap = Image.open(os.path.join(isl.DATA, 'textures', 'walker', mb.COLORMAP + '.jpg')).convert('RGB')
    full = colormap.size[0]
    crop = int(full * lay.PLAY / mb.HALF)
    left = (full - crop) // 2
    image = colormap.crop((left, left, left + crop, left + crop)).resize((size, size), Image.LANCZOS)
    draw = ImageDraw.Draw(image)
    scale = size / (2 * lay.PLAY)
    project = lambda px, py: ((px + lay.PLAY) * scale, (lay.PLAY - py) * scale)
    lava_polygon = [project(x, max(min(y, lay.PLAY), -lay.PLAY)) for x, y in lay.RIM]
    lava_polygon += [project(lay.PLAY, -lay.PLAY), project(lay.PLAY, lay.PLAY)]
    draw.polygon(lava_polygon, fill=(226, 96, 24))
    colors = {'stone': (150, 146, 136), 'brick': (110, 50, 44), 'metal': (96, 106, 118), 'rock': (112, 82, 58)}
    import inferno_balance as balance
    for kind, data in lay.ELEMENTS:
        color = colors.get(data.get('style'), (96, 106, 118))
        if kind == 'wall':
            _, pieces, _ = lay.wall_segments(data)
            for t0, t1 in pieces:
                draw.polygon([project(*p) for p in balance.wall_polygon(data['a'], data['b'], t0, t1, data['thick'])],
                             fill=color)
        elif kind == 'box':
            draw.polygon([project(*p) for p in data['points']], fill=color)
        else:
            draw.polygon([project(*p) for p in balance.circle(data['x'], data['y'], data['radius'])],
                         fill=(120, 80, 50) if kind == 'tank' else color)
    for part in balance.skeleton_parts():
        draw.polygon([project(*p) for p in part], fill=(220, 208, 180))
    for _, x, y in lay.BEACONS:
        radius = lay.BEACON_RADIUS * scale
        cx, cy = project(x, y)
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(240, 240, 240), width=2)
    for sign, color in ((1, (60, 110, 230)), (-1, (220, 60, 50))):
        for x in lay.SPAWN_XS:
            cx, cy = project(x * sign, lay.SPAWN_Y * sign)
            draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=color)
    path = os.path.join(isl.DATA, 'levelshots', mb.MAP + '.jpg')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.save(path, quality=90)


mb.layout = layout
mb.levelshot = levelshot
original_write_props = props.write_props


def write_props(compile_dir):
    """модели (скелеты), свет жаровен и звук лавы - в одном списке сущностей карты"""
    entities, rest = original_write_props(compile_dir)
    sounds = []
    for y in range(-1500, 1501, 500):
        sounds.append({'classname': 'target_speaker', 'origin': f'{int(lay.rim_x(y) + 140)} {y} {int(lay.LAVA_Z + 40)}',
                       'noise': 'sound/world/lava_loop.wav', 'spawnflags': '1'})
    # свет лавы: два ряда точечных источников над лавой (свет с поверхности - q3map_surfacelight -
    # считался больше получаса), оранжевые, на стены провала
    lava_lights = []
    for y in range(-2100, 2101, 240):
        for x, power in ((lay.rim_x(y) + 110, 900), (lay.FAR_CLIFF_X - 120, 700)):
            lava_lights.append({'classname': 'light', 'origin': f'{int(x)} {y} {int(lay.LAVA_Z + 36)}',
                                'light': str(power), '_color': '1 0.42 0.12'})
    return entities + LIGHT_ENTITIES + sounds + lava_lights, rest


props.write_props = write_props

if __name__ == '__main__':
    mb.main()
