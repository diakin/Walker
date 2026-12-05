"""Карта WALKER «Harbor» (wk_harbor) для захвата маяков (g_gametype 8), 05.12.2026.

python3 walker/tools/make_map_harbor.py <данные игры> <папка компиляции .../quake*/basewalker>

В духе Ultima Online (по скриншотам от пользователя): светлый день, сочная трава, серые скалы,
синее море. На севере (синие) деревня из брёвен под соломой с частоколом и елями, на юге
(красные) портовый город из камня и фахверка под черепицей со штабелями ящиков и бочек и дубами.
С востока поле ограничено морем: берег - пляжи, посередине каменная набережная с парапетом,
пирсы и корабли у них - антураж (туда не пройти). Робот, зашедший в море, идёт по дну (worldspawn
"sea": game G_SeaSink, bg_seaWalk), погружается и, когда вода закроет его с головой, тонет. С
запада, севера и юга - ярусы серых скал; на севере и юге они уходят в море мысами.

Телепорты - лунные врата (синий овал, как в UO): западные у скал <-> на площади гавани; пещеры в
западных скалах на севере и юге связаны между собой. Расстановка и баланс - harbor_layout.py,
harbor_balance.py; текстуры - make_harbor_textures.py.

Постройки - браши (освещение картой q3map, тени построек рисует игра); деревья и корабли -
модели (make_props, свет по вершинам, тени запекает q3map).

Сборка: walker/tools/build_harbor.sh <q3map> <bspc>.
"""
import math, os, sys, wave
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_map_beacons as mb          # подключает make_map_islands (sys.argv) и make_props
import harbor_layout as lay
import make_harbor_textures as htex
isl = mb.isl
props = mb.props

mb.MAP = 'wk_harbor'
mb.TITLE = 'Harbor'
mb.SHADER_FILE = 'walker_harbor'
mb.TERRAIN = 'terrain_harbor'
mb.COLORMAP = 'harbor_colormap'
mb.PLAY = lay.PLAY
mb.HALF = lay.HALF
mb.BASE_Z = lay.BASE_Z
mb.BEACON_RADIUS = lay.BEACON_RADIUS
mb.BEACONS = lay.BEACONS
mb.SPAWN_Y = lay.SPAWN_Y
mb.SPAWN_XS = []                        # появление пишет write_props (отражение север-юг, а не поворот)
mb.INTERMISSION = ('1500 -1700 700', '24 128 0')
mb.SPEAKERS = [(-900, 900), (-900, -900), (-200, 0)]
mb.AMBIENT = 14
mb.SUN_SHADOW = 0.55
mb.TERRAIN_SAMPLE = 16
mb.BARRIER = 0                          # край поля - скалы и море

isl.MAP_NAME = mb.MAP
isl.TERRAIN_SHADER = mb.TERRAIN
isl.HALF_X = isl.HALF_Y = mb.HALF
isl.PLAY_X = isl.PLAY_Y = mb.PLAY
isl.COARSE_CELL = 64
isl.CELL = 64
isl.TERRAIN_BOTTOM = lay.SEA_FLOOR - 64
# солнце высокое, тёплое, с северо-запада (как свет в UO - сверху слева), тени к юго-востоку
isl.SUN_AZIMUTH = 135.0
isl.SUN_ELEVATION = 52.0
isl.FOG_COLOR = (0.66, 0.75, 0.84)
isl.FOG_DISTANCE = 14000
isl.SKY_SHADER = 'harbor_sky'
SKY_NAME = 'env/walker_harbor_sky'

Z0 = lay.BASE_Z
NAV = os.environ.get('WALKER_NAV') == '1'

# единиц на повтор текстуры (рисунок 512)
TILE_UNITS = {
    'hb_log': 128, 'hb_log_end': 40, 'hb_bark': 72, 'hb_plank': 150, 'hb_plank_dark': 150, 'hb_thatch': 170,
    'hb_shingle': 150, 'hb_tile': 160, 'hb_crate': 52, 'hb_barrel': 48, 'hb_deck': 140, 'hb_hay': 110,
    'hb_logpile': 110, 'hb_stone': 190, 'hb_cobble': 210, 'hb_cliff': 420, 'hb_boulder': 260, 'hb_timber': 128,
    'hb_plaster': 200, 'hb_cave': 300, 'hb_iron': 64, 'hb_rope': 32, 'hb_hull': 140, 'hb_sail': 220,
    'hb_needles': 120, 'hb_leaves': 110, 'hb_water': 300,
}
TERRAIN_ONLY = {'hb_grass', 'hb_dirt', 'hb_sand', 'hb_seabed', 'hb_detail', 'hb_foam'}
WALL_TEXTURE = {'log': 'hb_log', 'plank': 'hb_plank', 'timber': 'hb_timber', 'stone': 'hb_stone'}
GABLE_TEXTURE = {'log': 'hb_plank', 'plank': 'hb_plank', 'timber': 'hb_plaster', 'stone': 'hb_stone'}
ROOF_TEXTURE = {'thatch': 'hb_thatch', 'shingle': 'hb_shingle', 'tile': 'hb_tile'}

# постройки отбрасывают игровые тени; скалы, глыбы и рельеф - запечённые
CASTER_TEXTURES = {'hb_log', 'hb_log_end', 'hb_bark', 'hb_plank', 'hb_plank_dark', 'hb_thatch', 'hb_shingle', 'hb_tile',
                   'hb_crate', 'hb_barrel', 'hb_hay', 'hb_logpile', 'hb_stone', 'hb_timber', 'hb_plaster', 'hb_deck'}
isl.SHADOW_CASTER_SHADERS.update(CASTER_TEXTURES)
isl.LIGHTMAP_SAMPLE_SIZE.update({name: 8 for name in CASTER_TEXTURES})
isl.LIGHTMAP_SAMPLE_SIZE.update({'hb_cliff': 12, 'hb_boulder': 10, 'hb_cobble': 8, 'hb_cave': 12})
# деревья и корабли: тени запекает q3map (как деревья «Стройки»)
# (паруса, мачты, реи и снасти - нет: паруса освещаются по вершинам сетки 8 x 8, и тень тонкой
# мачты или каната затемняла целые клетки паруса - выходили тёмные квадраты)
# паруса: нижний предел освещённости (тёмная сторона - не чёрная, ткань просвечивает)
isl.MODEL_LIGHT_FLOOR['hb_sail'] = 0.3
isl.BAKED_SUN_SHADOW.update({'hb_needles', 'hb_leaves', 'hb_bark', 'hb_hull', 'hb_deck', 'hb_iron', 'hb_crate',
                             'hb_barrel'})
for name, units in TILE_UNITS.items():
    props.TILE[name] = units

original_texture_scale = isl.texture_scale


def texture_scale(shader):
    name = shader.split('/')[-1]
    if name in TILE_UNITS:
        return TILE_UNITS[name] / 512.0
    return original_texture_scale(shader)


isl.texture_scale = texture_scale


# ================================================================ браши с подгонкой текстуры

class FitBrush(isl.Brush):
    """браш, у граней которого может быть свой масштаб по s и t (подгонка рисунка к грани)."""

    def face(self, points, shader, shift=(0, 0), scale=None, scale_t=None):
        self.faces.append((points, shader, shift, scale, scale_t))

    def text(self, inside):
        lines = ['{']
        for points, shader, shift, scale, scale_t in self.faces:
            ordered = isl.oriented(points, inside)
            scale = scale or isl.texture_scale(shader)
            scale_t = scale_t or scale
            contents = isl.DETAIL if self.detail else 0
            coords = ' '.join('( ' + ' '.join(isl.fmt(value) for value in point) + ' )' for point in ordered)
            lines.append(f'{coords} {shader} {isl.fmt(shift[0])} {isl.fmt(shift[1])} 0 {isl.fmt(scale)} {isl.fmt(scale_t)} '
                         f'{contents} 0 0')
        lines.append('}')
        return '\n'.join(lines)


def projection_axes(normal):
    """оси проекции текстуры q3map (TextureAxisFromPlane) для нормали грани."""
    bases = [((0, 0, 1), (1, 0, 0), (0, -1, 0)), ((0, 0, -1), (1, 0, 0), (0, -1, 0)),
             ((1, 0, 0), (0, 1, 0), (0, 0, -1)), ((-1, 0, 0), (0, 1, 0), (0, 0, -1)),
             ((0, 1, 0), (1, 0, 0), (0, 0, -1)), ((0, -1, 0), (1, 0, 0), (0, 0, -1))]
    best, best_dot = bases[0], -1
    for base in bases:
        dot = float(np.dot(normal, base[0]))
        if dot > best_dot + 1e-6:
            best, best_dot = base, dot
    return np.array(best[1], float), np.array(best[2], float)


def fitted(corners, normal, width_px=512, height_px=512):
    """сдвиг и масштаб (s, t), при которых рисунок width_px x height_px ложится ровно на грань
    с углами corners (её проекцию на плоскость текстуры)."""
    s_axis, t_axis = projection_axes(normal)
    s_values = [float(np.dot(point, s_axis)) for point in corners]
    t_values = [float(np.dot(point, t_axis)) for point in corners]
    scale_s = max(1e-3, (max(s_values) - min(s_values)) / width_px)
    scale_t = max(1e-3, (max(t_values) - min(t_values)) / height_px)
    return (-min(s_values) / scale_s, -min(t_values) / scale_t), scale_s, scale_t


def convex_brush(bottom, top, side, top_shader=None, bottom_shader=isl.CAULK, fit_sides=False, fit_top=False,
                 caster=True, level=props.CASTER_BOTH, fit_height=None):
    """выпуклый браш между многоугольником bottom (на своих z) и top - подобным ему (той же формы,
    сдвинутым и уменьшенным), вершины [(x, y, z)] против часовой стрелки сверху. fit_sides -
    рисунок ложится на каждую боковую грань целиком (ящики, бочки, торцы)."""
    brush = FitBrush(True)
    count = len(bottom)
    bottom = [np.array(point, float) for point in bottom]
    top = [np.array(point, float) for point in top]
    top_shader = top_shader or side
    if fit_top:
        normal = np.cross(top[1] - top[0], top[2] - top[0])
        normal /= np.linalg.norm(normal)
        shift, scale_s, scale_t = fitted(top, normal)
        brush.face([tuple(p) for p in top[:3]], isl.tex(top_shader), shift, scale_s, scale_t)
    else:
        brush.face([tuple(p) for p in top[:3]], isl.tex(top_shader))
    brush.face([tuple(p) for p in bottom[:3]], isl.tex(bottom_shader))
    center = (sum(bottom) + sum(top)) / (2 * count)
    for index in range(count):
        a, b = bottom[index], bottom[(index + 1) % count]
        c = top[index]
        if fit_sides:
            d = top[(index + 1) % count]
            normal = np.cross(b - a, c - a)
            normal /= np.linalg.norm(normal) + 1e-9
            if np.dot(normal, center - a) > 0:
                normal = -normal
            shift, scale_s, scale_t = fitted([a, b, c, d], normal)
            if fit_height:          # по высоте - на заданную высоту (обручи бочки на месте)
                t_axis = projection_axes(normal)[1]
                t_values = [float(np.dot(point, t_axis)) for point in (a, b, c, d)]
                scale_t = fit_height / 512.0
                shift = (shift[0], -min(t_values) / scale_t)
            brush.face([tuple(a), tuple(b), tuple(c)], isl.tex(side), shift, scale_s, scale_t)
        else:
            brush.face([tuple(a), tuple(b), tuple(c)], isl.tex(side))
    isl.BRUSHES.append((brush, tuple(center)))
    if caster and (side in isl.SHADOW_CASTER_SHADERS or top_shader in isl.SHADOW_CASTER_SHADERS):
        props.caster([tuple(p) for p in bottom + top], level)


def axes(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    along = np.array([dx / length, dy / length])
    return along, np.array([-along[1], along[0]]), length


def profile_prism(origin, along, normal, profile, half_thickness, face, side=None, caster=True,
                  level=props.CASTER_BOTH):
    """выпуклый браш: многоугольник profile [(u, z)] в вертикальной плоскости (u - вдоль along от
    origin), вытянутый по normal на ±half_thickness. face - лицевые грани, side - остальные."""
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
    for index in range(count):
        first, second = profile[index], profile[(index + 1) % count]
        brush.face([point(*first, half_thickness), point(*second, half_thickness), point(*first, -half_thickness)],
                   isl.tex(side))
    center_u = sum(p[0] for p in profile) / count
    center_z = sum(p[1] for p in profile) / count
    isl.BRUSHES.append((brush, point(center_u, center_z, 0)))
    if caster and (face in isl.SHADOW_CASTER_SHADERS or side in isl.SHADOW_CASTER_SHADERS):
        props.caster([point(u, z, w) for u, z in profile for w in (-half_thickness, half_thickness)], level)


def oriented_box(center, length, width, angle, z0, z1, side, top=None, bottom=isl.CAULK, fit=False,
                 level=props.CASTER_BOTH, caster=True):
    """блок по прямоугольнику (середина, длина вдоль angle, ширина) от z0 до z1."""
    corners = lay.rectangle(center, (length, width), angle)
    convex_brush([(x, y, z0) for x, y in corners], [(x, y, z1) for x, y in corners], side, top, bottom,
                 fit_sides=fit, fit_top=fit, level=level, caster=caster)


def frustum(x, y, r0, r1, z0, z1, side, top=None, sides=8, fit_height=None, rotation=0.0, level=props.CASTER_BOTH,
            caster=True):
    bottom = [(x + r0 * math.cos(rotation + 2 * math.pi * k / sides), y + r0 * math.sin(rotation + 2 * math.pi * k / sides), z0)
              for k in range(sides)]
    top_ring = [(x + r1 * math.cos(rotation + 2 * math.pi * k / sides), y + r1 * math.sin(rotation + 2 * math.pi * k / sides), z1)
                for k in range(sides)]
    if r1 < 1.5:                      # остриё: верх - маленький многоугольник
        top_ring = [(x + 1.5 * math.cos(rotation + 2 * math.pi * k / sides), y + 1.5 * math.sin(rotation + 2 * math.pi * k / sides),
                     z1) for k in range(sides)]
    convex_brush(bottom, top_ring, side, top, fit_sides=fit_height is not None, fit_height=fit_height, level=level,
                 caster=caster)


def ground_under(polygon):
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    return isl.ground_min(min(xs), min(ys), max(xs), max(ys)) - 4


# ================================================================ текстуры, небо, звуки

original_make_textures = isl.make_textures


def make_textures():
    original_make_textures()            # площадки маяков, светящиеся материалы и т. п.
    for name, picture in htex.textures().items():
        isl.TEXTURES[name] = picture
        if name in TERRAIN_ONLY:
            continue
        isl.save_texture(f'textures/walker/{name}', picture)
    make_sounds()


isl.make_textures = make_textures


def make_sky():
    size = 256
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
        color = isl.sky_color(direction)
        # море у горизонта: ниже горизонта не серая земля, а синева
        below = direction[..., 2] < 0
        color = np.where(below[..., None], np.array([46, 82, 126]) * (1 + direction[..., 2:3] * 0.5), color)
        picture = Image.fromarray(np.clip(color, 0, 255).astype(np.uint8)).resize((size * 2, size * 2), Image.BICUBIC)
        isl.save_texture(f'{SKY_NAME}_{suffix[texorder[axis]]}', picture, quality=90)


isl.make_sky = make_sky


def write_wave(path, signal, rate=22050, volume=0.8):
    signal = signal / (np.abs(signal).max() + 1e-9)
    data = (signal * volume * 32767).astype(np.int16)
    full = os.path.join(isl.DATA, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with wave.open(full, 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(data.tobytes())


def filtered_noise(count, rate, low, high, seed, tilt=0.0):
    random = np.random.default_rng(seed)
    spectrum = np.fft.rfft(random.normal(0, 1, count))
    frequency = np.fft.rfftfreq(count, 1 / rate)
    gain = ((frequency > low) & (frequency < high)) / np.maximum(frequency, 20) ** tilt
    return np.fft.irfft(spectrum * gain, count)


def loop_join(signal, rate, seconds=0.25):
    fade = int(rate * seconds)
    signal[:fade] = signal[:fade] * np.linspace(0, 1, fade) + signal[-fade:] * np.linspace(1, 0, fade)
    return signal[:-fade]


def make_sounds():
    """прибой (зацикленный), звуки врат (вход и выход), бульканье тонущего робота."""
    rate = 22050
    # прибой, 8 с: шум волн с медленными накатами, шипение пены
    count = rate * 8
    time = np.arange(count) / rate
    wash = filtered_noise(count, rate, 60, 1400, 61, tilt=0.6)
    hiss = filtered_noise(count, rate, 1500, 7000, 62)
    swell = 0.35 + 0.65 * np.clip(np.sin(2 * np.pi * time / 4.0 - 1.2), 0, 1) ** 1.5
    foam = np.clip(np.sin(2 * np.pi * time / 4.0 - 1.6), 0, 1) ** 3
    surf = wash / np.abs(wash).max() * swell + hiss / np.abs(hiss).max() * foam * 0.35
    write_wave('sound/world/sea_loop.wav', loop_join(surf, rate), rate, 0.7)
    # врата: нарастающий гул со свистом (вход) и спадающий (выход)
    count = int(rate * 1.1)
    time = np.arange(count) / rate
    for name, rising in (('telein', False), ('teleout', True)):
        share = time / time[-1]
        sweep = share if rising else 1 - share
        pitch = 180 + 900 * sweep
        phase = 2 * np.pi * np.cumsum(pitch) / rate
        tone = np.sin(phase) * 0.5 + np.sin(phase * 1.5) * 0.25 + np.sin(phase * 2.01) * 0.2
        shimmer = filtered_noise(count, rate, 2500, 8000, 63 + rising) * (0.5 + 0.5 * np.sin(2 * np.pi * 23 * time))
        envelope = np.sin(np.pi * share) ** 0.7 * (1 - 0.6 * share if not rising else 0.4 + 0.6 * share)
        signal = (tone + shimmer / np.abs(shimmer).max() * 0.4) * envelope
        write_wave(f'sound/world/{name}.wav', signal, rate, 0.7)
    # бульканье: пузыри разной высоты (зацикленное, 2 с) - пока робот тонет
    count = rate * 2
    time = np.arange(count) / rate
    random = np.random.default_rng(64)
    signal = filtered_noise(count, rate, 80, 600, 65) * 0.3
    for _ in range(60):
        start = random.random() * 1.9
        pitch = random.uniform(160, 520)
        length = random.uniform(0.03, 0.09)
        local = time - start
        mask = (local >= 0) & (local < length)
        envelope = np.sin(np.pi * local[mask] / length) ** 2
        signal[mask] += 0.6 * envelope * np.sin(2 * np.pi * pitch * local[mask] * (1 + 1.5 * local[mask] / length))
    write_wave('sound/world/sea_sink.wav', loop_join(signal, rate, 0.1), rate, 0.7)
    # всплеск при погружении с головой (игра: EV_WATER_UNDER - sound/player/watr_un.wav)
    count = int(rate * 0.9)
    time = np.arange(count) / rate
    splash = filtered_noise(count, rate, 200, 5000, 66) * np.exp(-time * 6)
    gulp = np.sin(2 * np.pi * (120 + 300 * np.exp(-time * 8)) * time) * np.exp(-time * 5) * 0.6
    write_wave('sound/player/watr_un.wav', splash / np.abs(splash).max() + gulp, rate, 0.7)


EXTRA_SHADERS = f"""textures/common/trigger
{{
	qer_trans 0.5
	surfaceparm nodraw
	surfaceparm nolightmap
	surfaceparm nomarks
}}
textures/walker/harbor_sky
{{
	qer_editorimage {SKY_NAME}_up.tga
	surfaceparm sky
	surfaceparm noimpact
	surfaceparm nolightmap
	surfaceparm nomarks
	q3map_sun 1 0.94 0.82 210 {isl.SUN_AZIMUTH:g} {isl.SUN_ELEVATION:g}
	q3map_surfacelight 0
	skyparms {SKY_NAME} - -
}}
textures/walker/hb_sea
{{
	qer_editorimage textures/walker/hb_water.tga
	qer_trans 0.5
	surfaceparm trans
	surfaceparm nonsolid
	surfaceparm water
	surfaceparm nolightmap
	surfaceparm nomarks
	tessSize 128
	deformVertexes wave 220 sin 0 1.5 0 0.18
	{{
		map textures/walker/hb_water.jpg
		blendFunc GL_SRC_ALPHA GL_ONE_MINUS_SRC_ALPHA
		alphaGen const 0.72
		rgbGen identity
		tcMod scale 0.55 0.55
		tcMod scroll 0.006 0.012
	}}
	{{
		map textures/walker/hb_water.jpg
		blendFunc GL_ONE GL_ONE
		rgbGen const ( 0.16 0.18 0.2 )
		tcMod transform 0.4 0.3 -0.3 0.4 0 0
		tcMod scroll -0.01 0.007
	}}
}}
textures/walker/hb_moongate_fx
{{
	qer_editorimage textures/walker/hb_moongate.tga
	surfaceparm trans
	surfaceparm nonsolid
	surfaceparm nolightmap
	surfaceparm nomarks
	surfaceparm noimpact
	cull none
	{{
		map textures/walker/hb_moongate.jpg
		blendFunc GL_ONE GL_ONE
		rgbGen wave sin 0.85 0.15 0 0.4
		tcMod turb 0 0.012 0 0.3
	}}
}}
textures/walker/hb_glow_fx
{{
	qer_editorimage textures/walker/hb_glow.tga
	surfaceparm trans
	surfaceparm nonsolid
	surfaceparm nolightmap
	surfaceparm nomarks
	surfaceparm noimpact
	cull none
	{{
		map textures/walker/hb_glow.jpg
		blendFunc GL_ONE GL_ONE
		rgbGen wave sin 0.7 0.3 0 0.25
	}}
}}
"""
mb.EXTRA_SHADERS = EXTRA_SHADERS
isl.EXTRA_DEFINED.update({'textures/common/trigger', 'textures/walker/harbor_sky', 'textures/walker/hb_sea', 'textures/walker/hb_moongate_fx',
                          'textures/walker/hb_glow_fx'})


# ================================================================ рельеф

def cave_floor(grid_x, grid_y):
    """доля «пол пещеры» (ровно на Z0) в точках: коридоры пещер в западных скалах."""
    weight = np.zeros_like(grid_x)
    for data in lay.GATES:
        if data['kind'] != 'cave':
            continue
        inside_x = smooth_step(-lay.PLAY - lay.CAVE_DEPTH - 80, -lay.PLAY - lay.CAVE_DEPTH, grid_x) * \
            smooth_step(-lay.PLAY + 160, -lay.PLAY + 60, grid_x)
        inside_y = smooth_step(150, 90, np.abs(grid_y - data['y']))
        weight = np.maximum(weight, inside_x * inside_y)
    return weight


def smooth_step(edge0, edge1, value):
    t = np.clip((value - edge0) / (edge1 - edge0), 0, 1)
    return t * t * (3 - 2 * t)


def height_map():
    """высоты на сетке CELL. Поле почти ровное (мягкие волны), под маяками и зонами появления
    ровно; на западе, севере и юге за границей поля поднимаются горы (их передний край закрыт
    ярусами скал); на востоке пляж уходит под воду, дно глубже с расстоянием от кромки, у
    набережной сразу глубоко."""
    half = mb.HALF
    step = isl.CELL
    xs = np.arange(-half, half + 1, step, dtype=float)
    ys = np.arange(-half, half + 1, step, dtype=float)
    grid_x, grid_y = np.meshgrid(xs, ys)
    shape = grid_x.shape
    waves = isl.fft_noise(0, 2.0, 1211, (shape[0] * 2, shape[1] * 2))[:shape[0], :shape[1]]
    bumps = isl.fft_noise(0, 1.4, 1212, (shape[0] * 2, shape[1] * 2))[:shape[0], :shape[1]]
    hills = isl.fft_noise(0, 1.6, 1213, (shape[0] * 2, shape[1] * 2))[:shape[0], :shape[1]]
    height = Z0 + 9 * waves + 2 * bumps
    flats = [(x, y, lay.BEACON_RADIUS + 50, 140) for _, x, y in lay.BEACONS]
    flats += [(-200, lay.SPAWN_Y, 560, 160), (-200, -lay.SPAWN_Y, 560, 160)]
    flats += [(data['x'], data['y'], 190, 120) for data in lay.GATES if data['kind'] == 'moongate']
    for center_x, center_y, radius, falloff in flats:
        distance = np.hypot(grid_x - center_x, (grid_y - center_y) * (1.0 if radius < 300 else 2.4))
        weight = smooth_step(radius + falloff, radius, distance)
        height = height * (1 - weight) + Z0 * weight
    # горы за скалами: запад, север, юг (на севере и юге - до моря)
    outside = np.maximum(np.maximum(np.abs(grid_y) - lay.PLAY, -grid_x - lay.PLAY), 0)
    rise = smooth_step(60, half - lay.PLAY - 100, outside)
    height += (520 + 160 * hills) * rise
    # пол пещер
    floor = cave_floor(grid_x, grid_y)
    height = height * (1 - floor) + Z0 * floor
    # море: от кромки берега дно уходит вниз
    shore = np.array([lay.shore_x(y) for y in ys])[:, None]
    distance = grid_x - shore
    depth = np.vectorize(lay.sea_depth)(distance)
    sea_bottom = lay.SEA_Z - depth
    quay = (np.abs(grid_y) <= lay.QUAY_Y0 + 1) & (grid_x > lay.QUAY_X - 1)
    sea_bottom = np.where(quay, np.minimum(sea_bottom, lay.SEA_Z - lay.HARBOR_DEPTH), sea_bottom)
    beach = smooth_step(-110, 0, distance)               # пляж: за 110 до кромки земля опускается к воде
    land = height * (1 - beach) + (lay.SEA_Z + 3) * beach
    height = np.where(distance > 0, np.minimum(sea_bottom, height), land)
    # мысы: скалы уходят в море, дно под ними поднимается к ним
    if NAV:
        field = (np.abs(height - Z0) < 14) & (distance < -120)
        height = np.where(field, Z0, height)
        height = np.round(height / 8) * 8
    height = np.round(height * 4) / 4
    return xs, ys, height


isl.height_map = height_map


def terrain_shader(points):
    a, b, c = [np.array(point, dtype=float) for point in points]
    normal = np.cross(b - a, c - a)
    normal /= np.linalg.norm(normal)
    mean_z = (a[2] + b[2] + c[2]) / 3
    if abs(normal[2]) < 0.72 and mean_z > Z0 + 20:
        return 'hb_cliff'
    return mb.TERRAIN


isl.terrain_shader = terrain_shader


ROADS = [   # дороги (полосы утоптанной земли на цветовой карте): ломаные
    [(-200, 1700), (-200, 1400), (-300, 1100), (-350, 700), (-260, 300), (-200, 0), (-180, -300), (-330, -700),
     (-300, -1100), (-200, -1400), (-200, -1700)],
    [(-640, 1560), (-900, 1300), (-1180, 1170), (-1450, 1000), (-1680, 880)],
    [(-640, -1560), (-900, -1300), (-1175, -1160), (-1450, -1000), (-1680, -880)],
    [(240, 1560), (560, 1300), (860, 1150), (1150, 1000)],
    [(240, -1560), (560, -1300), (895, -1135), (1150, -1000)],
    [(-200, 0), (300, 60), (700, 20), (930, 0), (1150, 0)],
    [(-200, 0), (-700, 20), (-1200, 0), (-1600, 0)],
    [(-1180, 1170), (-900, 600), (-560, 250), (-200, 0)],
    [(-1175, -1160), (-900, -600), (-560, -250), (-200, 0)],
    [(860, 1150), (650, 700), (300, 300), (-200, 0)],
    [(895, -1135), (650, -700), (300, -300), (-200, 0)],
]


def road_distance(world_x, world_y):
    """расстояние до ближайшей дороги"""
    best = np.full(world_x.shape, 1e9)
    for road in ROADS:
        for (x0, y0), (x1, y1) in zip(road, road[1:]):
            dx, dy = x1 - x0, y1 - y0
            length2 = dx * dx + dy * dy
            t = np.clip(((world_x - x0) * dx + (world_y - y0) * dy) / length2, 0, 1)
            best = np.minimum(best, np.hypot(world_x - x0 - t * dx, world_y - y0 - t * dy))
    return best


def harbor_colormap():
    """сочная трава двух тонов пятнами, дороги утоптанной земли, у берега песок (мокрый у кромки),
    под водой песчаное дно темнеет с глубиной; горы - скала."""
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

    variety = isl.normalize(noise(1.7, 1231))
    patches = isl.normalize(noise(1.2, 1232))
    jitter = noise(1.6, 1233)
    grass = isl.sample_tiled(isl.TEXTURES['hb_grass'], world_x, world_y, 180, pixel)
    grass2 = grass * np.array([0.82, 0.9, 0.7])
    dirt = isl.sample_tiled(isl.TEXTURES['hb_dirt'], world_x, world_y, 150, pixel)
    sand = isl.sample_tiled(isl.TEXTURES['hb_sand'], world_x, world_y, 170, pixel)
    seabed = isl.sample_tiled(isl.TEXTURES['hb_seabed'], world_x, world_y, 200, pixel)
    rock = isl.sample_tiled(isl.TEXTURES['hb_cliff'], world_x, world_y, 420, pixel)

    def mix(base, other, weight):
        return base * (1 - weight[..., None]) + other * weight[..., None]

    color = mix(grass, grass2, isl.soft(0.4, 0.62, variety))
    color = mix(color, color * np.array([1.08, 1.04, 0.86]), 0.5 * isl.soft(0.72, 0.88, patches))
    # дороги: утоптанная земля с травяными краями
    roads = road_distance(world_x, world_y)
    color = mix(color, dirt, isl.soft(46 + 14 * jitter, 22, roads) * 0.92)
    # дворы у домов: земля пятнами
    for kind, data in lay.ELEMENTS:
        if kind == 'house':
            cx, cy = data['center']
            yard = np.hypot(world_x - cx, world_y - cy) - max(data['size']) * 0.62
            color = mix(color, dirt * 1.04, isl.soft(40 + 30 * jitter, -10, yard) * 0.55)
    # песок у берега, мокрый у кромки, дно под водой
    shore = np.array([lay.shore_x(y) for y in coords_y])[:, None]
    to_shore = world_x - shore
    color = mix(color, sand, isl.soft(-210 + 40 * jitter, -120, to_shore))
    color = mix(color, sand * 0.78, isl.soft(-40, 0, to_shore) * 0.7)
    under = np.clip((lay.SEA_Z - height) / 160, 0, 1)
    color = mix(color, seabed * (1 - 0.55 * under[..., None]), isl.soft(lay.SEA_Z + 1, lay.SEA_Z - 6, height))
    # горы
    color = mix(color, rock, isl.soft(Z0 + 50, Z0 + 140, height + 30 * jitter))
    color *= (0.94 + 0.1 * isl.normalize(gaussian_filter(jitter, 3)))[..., None]
    return isl.to_image(color)


isl.make_colormap = harbor_colormap


# ================================================================ скалы и пещеры

def crag(front_points, outward, z0, z1, recess, shrink, texture='hb_cliff'):
    """скальный выступ: многоугольник основания front_points (против часовой), верх - его копия,
    уменьшенная в shrink раз и сдвинутая наружу на recess: грани наклонены назад, как у скалы."""
    polygon = convex_order(front_points)
    center = np.mean(np.array(polygon), axis=0)
    shift = np.array(outward, float) * recess
    top = [tuple(center + (np.array(p) - center) * shrink + shift) for p in polygon]
    convex_brush([(x, y, z0) for x, y in polygon], [(x, y, z1) for x, y in top], texture, texture, caster=False)


def cliff_band(points_along, outward, seed, height_range=(200, 340), depth=260, skip=()):
    """серая скала вдоль ломаной points_along (передний край), outward - единичный вектор наружу
    (за поле): три яруса скальных выступов с наклонными гранями, разной ширины и высоты, у
    подножия - глыбы. skip - отрезки [(центр, полуширина)], где скалы нет (пещеры)."""
    random = np.random.default_rng(seed)
    bottom = lay.SEA_FLOOR - 20
    outward = np.array(outward, float)
    for (ax, ay), (bx, by) in zip(points_along, points_along[1:]):
        start, end = np.array([ax, ay], float), np.array([bx, by], float)
        segment = end - start
        total = np.linalg.norm(segment)
        direction = segment / total
        position = 0.0
        while position < total - 1:
            step = min(random.uniform(60, 140), total - position)
            p0 = start + direction * position
            p1 = start + direction * (position + step)
            mid = (p0 + p1) / 2
            if any(np.linalg.norm(mid - np.array(center)) < width for center, width in skip):
                position += step
                continue
            if NAV:
                polygon = [tuple(p0), tuple(p1), tuple(p1 + outward * depth), tuple(p0 + outward * depth)]
                isl.add_prism(convex_order(polygon), bottom, 340, 'hb_cliff', 'hb_cliff', isl.CAULK, True)
                position += step
                continue
            # ярусы: (отступ от края, глубина, высота, наклон)
            tiers = [(random.uniform(-20, 10), random.uniform(90, 140), random.uniform(90, 190), random.uniform(18, 40)),
                     (random.uniform(50, 100), random.uniform(120, 170), random.uniform(*height_range), random.uniform(30, 70)),
                     (random.uniform(140, 200), depth, random.uniform(height_range[1], height_range[1] + 160),
                      random.uniform(40, 90))]
            for number, (inset, deep, height, recess) in enumerate(tiers):
                overlap = random.uniform(8, 24)
                q0 = p0 - direction * overlap
                q1 = p1 + direction * overlap
                front = [tuple(q0 + outward * (inset + random.uniform(-12, 12))),
                         tuple((q0 + q1) / 2 + outward * (inset - random.uniform(5, 35))),
                         tuple(q1 + outward * (inset + random.uniform(-12, 12))),
                         tuple(q1 + outward * (inset + deep)), tuple(q0 + outward * (inset + deep))]
                crag(front, outward, bottom, Z0 + height, recess, random.uniform(0.62, 0.85))
            if random.random() < 0.25:            # глыба у подножия
                foot = mid - outward * random.uniform(10, 40)
                rock_lump(foot[0], foot[1], random.uniform(30, 55), random.uniform(40, 90), random.integers(1 << 30))
            position += step


def convex_order(points):
    """выпуклая оболочка (против часовой стрелки)"""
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


def rock_lump(x, y, radius, height, seed, texture='hb_boulder'):
    """глыба: два-три куска с неровными краями, верхний меньше."""
    random = np.random.default_rng(seed)
    base = isl.ground_min(x - radius, y - radius, x + radius, y + radius) - 6
    polygon = [(x + radius * random.uniform(0.75, 1.1) * math.cos(2 * math.pi * k / 7 + random.uniform(-0.2, 0.2)),
                y + radius * random.uniform(0.75, 1.1) * math.sin(2 * math.pi * k / 7 + random.uniform(-0.2, 0.2)))
               for k in range(7)]
    for layer, (shrink, z0, z1) in enumerate(((1.0, base, Z0 + height - 26), (0.7, Z0 + height - 30, Z0 + height),
                                              (0.38, Z0 + height - 4, Z0 + height + 14))):
        if layer == 2 and random.random() < 0.5:
            continue
        center = np.mean(np.array(polygon), axis=0)
        jittered = [tuple(center + (np.array(p) - center) * shrink * random.uniform(0.85, 1.05)) for p in polygon]
        isl.add_prism(convex_order(jittered), z0, z1, texture, texture, isl.CAULK, True)


def cliffs():
    """серые скалы с запада, севера и юга; на севере и юге они уходят в море мысами."""
    edge = lay.PLAY + 10
    caves = [((-edge, data['y']), 110) for data in lay.GATES if data['kind'] == 'cave']
    cliff_band([(-edge, edge + 200), (-edge, -edge - 200)], (-1, 0), 1301, skip=caves)
    cliff_band([(edge + 260, edge), (lay.HALF - 40, edge)], (0, 1), 1302)
    cliff_band([(-edge - 200, -edge), (lay.HALF - 40, -edge)], (0, -1), 1303)
    cliff_band([(-edge - 200, edge), (edge + 260, edge)], (0, 1), 1304)
    # камни в море у мысов
    if not NAV:
        random = np.random.default_rng(1305)
        for sign in (1, -1):
            for _ in range(6):
                x = random.uniform(lay.shore_x(sign * 1700) + 150, lay.HALF - 300)
                y = sign * random.uniform(lay.PLAY - 220, lay.PLAY - 40)
                sea_rock(x, y, random.uniform(40, 80), random.uniform(30, 120), random.integers(1 << 30))


def sea_rock(x, y, radius, height, seed):
    """скала из воды: от дна до SEA_Z + height."""
    random = np.random.default_rng(seed)
    polygon = [(x + radius * random.uniform(0.7, 1.1) * math.cos(2 * math.pi * k / 7),
                y + radius * random.uniform(0.7, 1.1) * math.sin(2 * math.pi * k / 7)) for k in range(7)]
    isl.add_prism(convex_order(polygon), lay.SEA_FLOOR - 20, lay.SEA_Z + height * 0.7, 'hb_cliff', 'hb_cliff', isl.CAULK,
                  True)
    center = np.array([x, y])
    upper = [tuple(center + (np.array(p) - center) * 0.6) for p in polygon]
    isl.add_prism(convex_order(upper), lay.SEA_Z + height * 0.7 - 4, lay.SEA_Z + height, 'hb_cliff', 'hb_cliff',
                  isl.CAULK, True)


def cave(data):
    """пещера в западной скале: проход от входа (x = -PLAY) вглубь на CAVE_DEPTH, стены, свод,
    глыбы у входа; в глубине - синее свечение врат и сам триггер (entities)."""
    y = data['y']
    x_in = -lay.PLAY - 10
    x_back = -lay.PLAY - lay.CAVE_DEPTH
    width = 76                            # полуширина прохода
    roof = Z0 + 170
    bottom = Z0 - 30
    texture = 'hb_cave'
    if NAV:
        for sign in (1, -1):
            isl.add_box(x_back - 60, y + sign * width, bottom, x_in + 40, y + sign * (width + 140), 400, 'hb_cliff')
        isl.add_box(x_back - 60, y - width, roof, x_in + 40, y + width, 400, 'hb_cliff')
        isl.add_box(x_back - 120, y - width, bottom, x_back, y + width, 400, 'hb_cliff')
        return
    random = np.random.default_rng(int(abs(y)) + 7)
    # стены: по три неровных куска с каждой стороны
    for sign in (1, -1):
        x = x_back - 40
        while x < x_in + 30:
            step = random.uniform(60, 90)
            inner = width + random.uniform(-6, 10)
            polygon = [(x, y + sign * inner), (x + step, y + sign * (inner + random.uniform(-8, 8))),
                       (x + step, y + sign * (width + 160)), (x, y + sign * (width + 160))]
            isl.add_prism(convex_order(polygon), bottom, roof + 60, 'hb_cliff', texture if x < x_in - 40 else 'hb_cliff',
                          isl.CAULK, True)
            x += step
    # свод: ступенями ниже к глубине
    for number, (x0, x1) in enumerate(((x_back - 40, x_back + 70), (x_back + 70, x_in - 30), (x_in - 30, x_in + 20))):
        low = roof - (24 if number == 0 else 0) + (14 if number == 2 else 0)
        isl.add_box(x0, y - width - 20, low, x1, y + width + 20, roof + 120, 'hb_cliff', 'hb_cave', 'hb_cave')
    isl.add_box(x_back - 120, y - width - 20, bottom, x_back - 30, y + width + 20, roof + 100, 'hb_cave')
    # глыбы у входа
    for sign in (1, -1):
        rock_lump(x_in + 40, y + sign * (width + 40), 46, 120, random.integers(1 << 30))
    # свечение врат в глубине: овал на задней стене
    gate_oval(x_back - 30 + 6, y, 0, Z0 + 4, 100, 150)


# ================================================================ море, набережная, пирсы

def sea():
    """вода одним объёмом от дна до SEA_Z по всему морю."""
    x0 = min(x for x, _ in lay.SHORE) - 140
    isl.add_box(x0, -lay.HALF, lay.SEA_FLOOR - 30, lay.HALF, lay.HALF, lay.SEA_Z, 'hb_sea', 'hb_sea', 'hb_sea')


def quay():
    """набережная: каменная стенка от дна, мощёный край, парапет со столбиками - сойти в воду
    нельзя; к пирсам тоже (ящики и бочки у входа на пирсы)."""
    y0, y1 = lay.QUAY_Y1 - 60, lay.QUAY_Y0 + 60
    x = lay.QUAY_X
    bottom = lay.SEA_Z - lay.HARBOR_DEPTH - 30
    isl.add_box(x - 90, y0, bottom, x, y1, Z0 + 2, 'hb_stone', 'hb_cobble')
    # концы набережной: стенка поворачивает к берегу
    for y_end, sign in ((y1, 1), (y0, -1)):
        isl.add_box(x - 90, y_end, bottom, x + 16, y_end + sign * 40, Z0 + 6, 'hb_stone', 'hb_stone')
    # парапет и столбики (тумбы)
    isl.add_box(x - 22, y0, Z0, x - 2, y1, Z0 + 28, 'hb_stone', 'hb_stone')
    for y in range(int(y0) + 40, int(y1) - 20, 90):
        frustum(x - 12, y, 9, 8, Z0 + 26, Z0 + 46, 'hb_iron', 'hb_iron', sides=8, level=props.CASTER_FULL)
    if NAV:
        isl.add_box(x - 22, y0, Z0, x - 2, y1, Z0 + 120, 'clip_solid', 'clip_solid', 'clip_solid')
        return
    # невидимая стена над парапетом: роботы не перешагнут и не перепрыгнут
    isl.add_box(x - 22, y0, Z0 + 28, x - 2, y1, Z0 + 300, 'common/clip', 'common/clip', 'common/clip')
    # гавань закрыта невидимыми стенами со всех сторон моря
    clip = 'common/clip'
    for bx0, by0, bx1, by1 in ((x, lay.HARBOR_Y0, lay.HARBOR_X1, lay.HARBOR_Y0 + 24),
                               (x, lay.HARBOR_Y1 - 24, lay.HARBOR_X1, lay.HARBOR_Y1),
                               (lay.HARBOR_X1, lay.HARBOR_Y1 - 24, lay.HARBOR_X1 + 24, lay.HARBOR_Y0 + 24)):
        isl.add_box(bx0, by0, lay.SEA_FLOOR - 30, bx1, by1, Z0 + 400, clip, clip, clip)
    # мощёная площадь гавани
    paving(lay.gate('gate_harbor')['x'] - 150, -230, x - 90, 230)


def paving(x0, y0, x1, y1):
    """мощение брусчаткой: тонкий браш поверх рельефа (на шаг робота)."""
    for bx in np.arange(x0, x1, 128):
        for by in np.arange(y0, y1, 128):
            cx1, cy1 = min(bx + 128, x1), min(by + 128, y1)
            base = isl.ground_min(bx, by, cx1, cy1) - 6
            isl.add_box(bx, by, base, cx1, cy1, Z0 + 2, 'hb_stone', 'hb_cobble')


def piers():
    """пирсы на сваях от набережной в море; на корнях - ящики и бочки."""
    if NAV:
        return
    random = np.random.default_rng(1401)
    for y, length, width in lay.PIERS:
        x0, x1 = lay.QUAY_X, lay.QUAY_X + length
        deck_z = Z0 - 2
        isl.add_box(x0, y - width / 2, deck_z - 8, x1, y + width / 2, deck_z, 'hb_plank', 'hb_deck')
        # сваи по краям через 70
        for px in np.arange(x0 + 40, x1, 70):
            for side in (-1, 1):
                frustum(px, y + side * (width / 2 - 4), 7, 6, lay.SEA_FLOOR, deck_z + (26 if px > x1 - 50 else 4), 'hb_bark',
                        'hb_log_end', sides=8, level=props.CASTER_FULL)
        # швартовые тумбы и груз на пирсе
        for px in np.arange(x0 + 120, x1 - 40, 160):
            crate_box(px, y + random.uniform(-width / 4, width / 4), deck_z, random.uniform(22, 28), random.uniform(0, 30))
        barrel_brush(x1 - 30, y + width / 2 - 16, deck_z, 13, 26)
        barrel_brush(x1 - 58, y + width / 2 - 14, deck_z, 13, 26)


def crate_box(x, y, z, half, angle, height=None):
    """ящик (рисунок ложится на каждую грань целиком)."""
    height = height or 2 * half
    corners = lay.rectangle((x, y), (2 * half, 2 * half), angle)
    convex_brush([(cx, cy, z) for cx, cy in corners], [(cx, cy, z + height) for cx, cy in corners], 'hb_crate', 'hb_crate',
                 fit_sides=True, fit_top=True, level=props.CASTER_FULL)


def barrel_brush(x, y, z, radius, height, level=props.CASTER_FULL):
    """бочка: две усечённые призмы (пузо посередине), обручи по высоте на месте."""
    middle = z + height / 2
    frustum(x, y, radius * 0.86, radius, z, middle, 'hb_barrel', 'hb_log_end', sides=10, fit_height=height, level=level)
    convex_brush([(x + radius * math.cos(2 * math.pi * k / 10), y + radius * math.sin(2 * math.pi * k / 10), middle) for k in range(10)],
                 [(x + radius * 0.86 * math.cos(2 * math.pi * k / 10), y + radius * 0.86 * math.sin(2 * math.pi * k / 10), z + height)
                  for k in range(10)], 'hb_barrel', 'hb_log_end', fit_sides=True, fit_height=height, level=level)


# ================================================================ постройки

def house(data):
    """дом: каменный цоколь, стены (брёвна, доски, фахверк, камень), угловые столбы, окна со
    ставнями, дверь, двускатная крыша с напуском, фронтоны, конёк; у каменных и фахверковых -
    труба."""
    cx, cy = data['center']
    length, width = data['size']
    angle = data['angle']
    walls = data['walls']
    height = data['height']
    along = np.array([math.cos(math.radians(angle)), math.sin(math.radians(angle))])
    across = np.array([-along[1], along[0]])
    corners = lay.rectangle((cx, cy), (length, width), angle)
    base = ground_under(lay.rectangle((cx, cy), (length + 10, width + 10), angle))
    top = Z0 + height
    wall_texture = WALL_TEXTURE[walls]
    if NAV:
        oriented_box((cx, cy), length, width, angle, base, top + data['ridge'] * 0.5, 'clip_solid', caster=False)
        return
    # цоколь
    oriented_box((cx, cy), length + 8, width + 8, angle, base, Z0 + 10, 'hb_stone', 'hb_stone', level=props.CASTER_FULL)
    # стены
    oriented_box((cx, cy), length, width, angle, Z0 + 10, top, wall_texture, isl.CAULK)
    # угловые столбы
    for corner in corners:
        if walls == 'log':
            frustum(corner[0], corner[1], 10, 9, Z0 + 8, top + 6, 'hb_bark', 'hb_log_end', sides=8, level=props.CASTER_FULL)
        elif walls in ('timber', 'plank'):
            oriented_box(corner, 14, 14, angle, Z0 + 8, top, 'hb_plank_dark', 'hb_plank_dark', level=props.CASTER_FULL)
        else:
            oriented_box(corner, 18, 18, angle, Z0 + 8, top + 2, 'hb_stone', 'hb_stone', level=props.CASTER_FULL)
    # окна со ставнями и дверь на длинных сторонах
    for side in (1, -1):
        face_center = np.array([cx, cy]) + across * side * (width / 2 + 1.5)
        count = max(1, int(length // 90))
        for number in range(count):
            u = (number + 0.5) / count - 0.5
            point = face_center + along * u * length * 0.8
            if side == 1 and number == count // 2:
                # дверь
                oriented_box(tuple(point), 30, 5, angle, Z0 + 10, Z0 + 10 + min(56, height * 0.5), 'hb_plank_dark',
                             'hb_plank_dark', level=props.CASTER_FULL)
                oriented_box(tuple(point + across * side * 2), 38, 4, angle, Z0 + 10 + min(56, height * 0.5),
                             Z0 + 16 + min(56, height * 0.5), 'hb_plank_dark', 'hb_plank_dark', level=props.CASTER_FULL)
                continue
            window_z = Z0 + height * 0.5
            oriented_box(tuple(point), 22, 4, angle, window_z, window_z + 26, 'hb_cave', 'hb_plank_dark', caster=False)
            for shutter in (-1, 1):
                oriented_box(tuple(point + along * shutter * 17), 12, 6, angle, window_z - 2, window_z + 28, 'hb_plank_dark',
                             'hb_plank_dark', level=props.CASTER_FULL)
    # торцы: по окну
    for side in (1, -1):
        point = np.array([cx, cy]) + along * side * (length / 2 + 1.5)
        window_z = Z0 + height * 0.5
        oriented_box(tuple(point), 4, 22, angle, window_z, window_z + 26, 'hb_cave', 'hb_plank_dark', caster=False)
    peak = roof(data, along, across, top)
    if walls in ('stone', 'timber'):
        chimney = np.array([cx, cy]) + along * length * 0.3 + across * width * 0.18
        oriented_box(tuple(chimney), 22, 22, angle, top, peak + 24, 'hb_stone', 'hb_stone')
        oriented_box(tuple(chimney), 28, 28, angle, peak + 24, peak + 30, 'hb_stone', 'hb_stone', level=props.CASTER_FULL)


def roof(data, along, across, top):
    """двускатная крыша вдоль длинной стороны: два ската толщиной 11 с напуском, фронтоны, конёк.
    Уклон не меньше 49°, чтобы q3map клал рисунок рядами по скату (проекция на стену). Низ ската
    над стеной - на 2 ниже её верха (без щели под карнизом)."""
    cx, cy = data['center']
    length, width = data['size']
    overhang = 16
    half = width / 2 + overhang
    ridge = max(data['ridge'], half * 1.15)
    slope = ridge / half
    thick = 11
    roof_texture = ROOF_TEXTURE[data['roof']]
    gable = GABLE_TEXTURE[data['walls']]
    center = (cx, cy)
    # верх ската: z(u) = peak - slope * |u|; низ - на thick (у конька на 1.4 thick) ниже
    under = lambda u: thick * (1.4 - 0.4 * u / half)
    peak = top - 2 + slope * width / 2 + under(width / 2)
    eave_z = peak - slope * half
    # фронтоны: треугольник над стеной по торцам, вершина внутри ската
    profile_prism(center, across, along, [(-width / 2, top), (width / 2, top), (0, peak - 6)], length / 2, gable, gable)
    for side in (1, -1):
        eave = (side * half, eave_z)
        eave_low = (side * half, eave_z - thick)
        ridge_top = (0, peak)
        ridge_low = (0, peak - thick * 1.4)
        profile = [eave_low, eave, ridge_top, ridge_low] if side < 0 else [eave, eave_low, ridge_low, ridge_top]
        profile_prism(center, across, along, profile, length / 2 + 12, roof_texture, roof_texture)
    # конёк
    ridge_profile = [(math.cos(2 * math.pi * k / 8) * 9, peak - 2 + math.sin(2 * math.pi * k / 8) * 7) for k in range(8)]
    profile_prism(center, across, along, ridge_profile, length / 2 + 14,
                  roof_texture if data['roof'] == 'thatch' else 'hb_plank_dark', 'hb_plank_dark', level=props.CASTER_FULL)
    return peak


def fence(data):
    a, b = data['a'], data['b']
    along, normal, length = axes(a, b)
    style = data['style']
    height = data['height']
    thick = data['thick']
    random = np.random.default_rng(int(abs(a[0] * 7 + a[1] * 3)))
    base = ground_under(lay.fence_polygon(data))
    if NAV:
        convex_brush([(x, y, base) for x, y in lay.fence_polygon(data)],
                     [(x, y, Z0 + height) for x, y in lay.fence_polygon(data)], 'clip_solid', caster=False)
        return
    origin = np.array(a, float)
    if style == 'palisade':
        # частокол: заострённые брёвна вплотную, позади поперечина
        spacing = thick * 0.92
        count = int(length // spacing) + 1
        props.caster([(x, y, z) for x, y in lay.fence_polygon(data) for z in (base, Z0 + height)], props.CASTER_SIMPLE)
        for number in range(count):
            point = origin + along * min(length, number * spacing + spacing / 2)
            top = Z0 + height + random.uniform(-10, 6)
            radius = thick / 2 + 1
            rotation = random.uniform(0, 1)
            frustum(point[0], point[1], radius, radius * 0.95, base, top - 16, 'hb_bark', 'hb_log_end', sides=6,
                    rotation=rotation, level=props.CASTER_FULL)
            frustum(point[0], point[1], radius * 0.95, 0, top - 16, top, 'hb_bark', 'hb_bark', sides=6, rotation=rotation,
                    caster=False)
        for z in (Z0 + height * 0.3, Z0 + height * 0.7):
            back = -normal * (thick / 2 + 4)
            profile_prism(tuple(origin + back), along, normal, [(0, z), (length, z), (length, z + 9), (0, z + 9)], 4,
                          'hb_bark', 'hb_bark', level=props.CASTER_FULL)
    elif style == 'stone':
        # каменная ограда: кладка, плиты сверху, квадратные столбы через ~110 с шапками
        profile_prism(tuple(origin), along, normal, [(0, base), (length, base), (length, Z0 + height - 8), (0, Z0 + height - 8)],
                      thick / 2, 'hb_stone', 'hb_stone')
        profile_prism(tuple(origin), along, normal, [(0, Z0 + height - 8), (length, Z0 + height - 8), (length, Z0 + height),
                                                     (0, Z0 + height)], thick / 2 + 3, 'hb_stone', 'hb_stone',
                      level=props.CASTER_FULL)
        count = max(2, int(round(length / 110)) + 1)
        for number in range(count):
            point = origin + along * (length * number / (count - 1))
            angle = math.degrees(math.atan2(along[1], along[0]))
            oriented_box(tuple(point), thick + 14, thick + 14, angle, base, Z0 + height + 14, 'hb_stone', 'hb_stone',
                         level=props.CASTER_FULL)
            frustum(point[0], point[1], (thick + 18) * 0.7, 3, Z0 + height + 14, Z0 + height + 30, 'hb_stone', 'hb_stone',
                    sides=4, rotation=math.radians(angle) + math.pi / 4, level=props.CASTER_FULL)
    else:
        # жерди: столбы через 60 и две жерди
        count = max(2, int(round(length / 60)) + 1)
        for number in range(count):
            point = origin + along * (length * number / (count - 1))
            frustum(point[0], point[1], 7, 6, base, Z0 + height + 6, 'hb_bark', 'hb_log_end', sides=6,
                    level=props.CASTER_FULL)
        for z in (Z0 + 18, Z0 + height * 0.75):
            profile_prism(tuple(origin), along, normal, [(0, z), (length, z), (length, z + 8), (0, z + 8)], 4, 'hb_bark',
                          'hb_bark', level=props.CASTER_FULL)
        # низ закрыт невидимо: робот не пролезет под жердью
        convex_brush([(x, y, base) for x, y in lay.fence_polygon(data)],
                     [(x, y, Z0 + height) for x, y in lay.fence_polygon(data)], 'common/clip', caster=False)


def tower(data):
    x, y, radius, height = data['x'], data['y'], data['radius'], data['height']
    base = isl.ground_min(x - radius, y - radius, x + radius, y + radius) - 4
    top = Z0 + height
    if NAV:
        frustum(x, y, radius, radius, base, top, 'clip_solid', sides=12, caster=False)
        return
    if height < 100:
        # колодец: каменное кольцо, тёмная вода внутри, два столба и навес
        frustum(x, y, radius, radius - 2, base, Z0 + 34, 'hb_stone', 'hb_cave', sides=12)
        for side in (-1, 1):
            frustum(x + side * radius * 0.75, y, 5, 5, Z0 + 30, Z0 + 92, 'hb_bark', 'hb_log_end', sides=6,
                    level=props.CASTER_FULL)
        profile_prism((x, y), np.array([0.0, 1.0]), np.array([1.0, 0.0]),
                      [(-radius * 0.75, Z0 + 86), (radius * 0.75, Z0 + 86), (0, Z0 + 116)], radius * 0.95, 'hb_shingle',
                      'hb_plank_dark')
        profile_prism((x, y), np.array([1.0, 0.0]), np.array([0.0, 1.0]), [(-radius * 0.8, Z0 + 70), (radius * 0.8, Z0 + 70),
                                                                          (radius * 0.8, Z0 + 76), (-radius * 0.8, Z0 + 76)],
                      3, 'hb_bark', 'hb_bark', level=props.CASTER_FULL)
        return
    # башня: цоколь, ствол из камня (чуть сужается), карниз, коническая крыша; окна-бойницы
    frustum(x, y, radius + 8, radius + 6, base, Z0 + 16, 'hb_stone', 'hb_stone', sides=16)
    frustum(x, y, radius, radius * 0.94, Z0 + 16, top, 'hb_stone', isl.CAULK, sides=16)
    frustum(x, y, radius * 0.94 + 8, radius * 0.94 + 10, top, top + 10, 'hb_stone', 'hb_stone', sides=16,
            level=props.CASTER_FULL)
    frustum(x, y, radius * 0.94 + 16, 0, top + 10, top + 10 + radius * 1.7, 'hb_tile', 'hb_tile', sides=16)
    for level_z in (Z0 + height * 0.35, Z0 + height * 0.7):
        for k in range(4):
            angle = math.pi / 4 + k * math.pi / 2 + (0.4 if level_z > Z0 + height * 0.5 else 0)
            point = (x + math.cos(angle) * (radius * 0.97), y + math.sin(angle) * (radius * 0.97))
            oriented_box(point, 6, 12, math.degrees(angle), level_z, level_z + 30, 'hb_cave', 'hb_stone', caster=False)


def stack(data):
    cx, cy = data['center']
    length, width = data['size']
    angle = data['angle']
    height = data['height']
    kind = data['kind']
    polygon = lay.rectangle((cx, cy), (length, width), angle)
    base = ground_under(polygon)
    random = np.random.default_rng(int(abs(cx * 3 + cy * 5)))
    along = np.array([math.cos(math.radians(angle)), math.sin(math.radians(angle))])
    across = np.array([-along[1], along[0]])
    if NAV:
        oriented_box((cx, cy), length, width, angle, base, Z0 + height, 'clip_solid', caster=False)
        return
    if kind == 'crates':
        # ящики в два яруса: нижний ряд сплошной, верхний с промежутками
        size = min(width, height / 2)
        count = max(1, int(round(length / size)))
        rows = max(1, int(round(width / size)))
        cell_l, cell_w = length / count, width / rows
        props.caster([(x, y, z) for x, y in polygon for z in (base, Z0 + height)], props.CASTER_SIMPLE)
        for row in range(rows):
            for number in range(count):
                point = np.array([cx, cy]) + along * ((number + 0.5) * cell_l - length / 2) + across * ((row + 0.5) * cell_w - width / 2)
                half = min(cell_l, cell_w) / 2 - 1
                crate_box(point[0], point[1], base, half, angle + random.uniform(-3, 3), height=Z0 + height / 2 - base)
                if random.random() < 0.72:
                    upper = half * random.uniform(0.8, 0.95)
                    crate_box(point[0] + random.uniform(-3, 3), point[1] + random.uniform(-3, 3), Z0 + height / 2, upper,
                              angle + random.uniform(-12, 12), height=min(2 * upper, height / 2))
        return
    if kind == 'barrels':
        radius = min(width / 2, 30) - 1
        count = max(1, int(length // (2 * radius + 2)))
        rows = max(1, int(width // (2 * radius + 2)))
        props.caster([(x, y, z) for x, y in polygon for z in (base, Z0 + height)], props.CASTER_SIMPLE)
        layer = height / 2
        for row in range(rows):
            for number in range(count):
                point = np.array([cx, cy]) + along * ((number + 0.5) * length / count - length / 2) + \
                    across * ((row + 0.5) * width / rows - width / 2)
                barrel_brush(point[0], point[1], base, radius, Z0 + layer - base)
                if random.random() < 0.65:
                    barrel_brush(point[0] + random.uniform(-2, 2), point[1] + random.uniform(-2, 2), Z0 + layer,
                                 radius * 0.95, layer)
        # невидимая стена: между бочками не пройти
        convex_brush([(x, y, base) for x, y in polygon], [(x, y, Z0 + height * 0.5) for x, y in polygon], 'common/clip',
                     caster=False)
        return
    if kind == 'hay':
        # стог: блок со скруглённым верхом (полувосьмиугольник вдоль длины)
        oriented_box((cx, cy), length, width, angle, base, Z0 + height * 0.45, 'hb_hay', 'hb_hay')
        profile = [(math.cos(math.pi * k / 6) * width / 2, Z0 + height * 0.45 + math.sin(math.pi * k / 6) * height * 0.55)
                   for k in range(7)]
        profile_prism((cx, cy), across, along, profile, length / 2, 'hb_hay', 'hb_hay')
        return
    # поленница: брёвна рядами треугольником, торцы с кольцами
    radius = 13
    rows = max(1, int((height - 4) // (radius * 1.75)))
    oriented_box((cx, cy), length - 8, width - 8, angle, base, Z0 + 4, 'hb_bark', 'hb_bark', caster=False)
    for row in range(rows):
        count = max(1, int(width // (2 * radius)) - row)
        for number in range(count):
            u = (number - (count - 1) / 2) * 2 * radius
            z = Z0 + 4 + radius + row * radius * 1.73
            circle = [(u + math.cos(2 * math.pi * k / 10) * radius, z + math.sin(2 * math.pi * k / 10) * radius) for k in range(10)]
            log_profile(np.array([cx, cy]), across, along, circle, length / 2 + random.uniform(-8, 4))


def log_profile(origin, across, along, circle, half_length):
    """бревно поленницы: кора по бокам, торцы - кольца на всю грань."""
    brush = FitBrush(True)

    def point(u, z, w):
        xy = origin + across * u + along * w
        return np.array([xy[0], xy[1], z])
    count = len(circle)
    for sign in (1, -1):
        corners = [point(u, z, sign * half_length) for u, z in circle]
        normal = np.array([along[0], along[1], 0.0]) * sign
        shift, scale_s, scale_t = fitted(corners, normal)
        brush.face([tuple(corners[0]), tuple(corners[1]), tuple(corners[2])], isl.tex('hb_log_end'), shift, scale_s, scale_t)
    for index in range(count):
        (u0, z0), (u1, z1) = circle[index], circle[(index + 1) % count]
        brush.face([tuple(point(u0, z0, half_length)), tuple(point(u1, z1, half_length)), tuple(point(u0, z0, -half_length))],
                   isl.tex('hb_bark'))
    isl.BRUSHES.append((brush, tuple(point(np.mean([c[0] for c in circle]), np.mean([c[1] for c in circle]), 0))))
    props.caster([tuple(point(u, z, w)) for u, z in circle for w in (-half_length, half_length)], props.CASTER_FULL)


def standing_stone(data):
    x, y = data['x'], data['y']
    polygon = lay.rectangle((x, y), (data['length'], data['width']), data['angle'])
    base = ground_under(polygon) - 4
    top = Z0 + data['height']
    if NAV:
        convex_brush([(px, py, base) for px, py in polygon], [(px, py, top) for px, py in polygon], 'clip_solid', caster=False)
        return
    random = np.random.default_rng(int(abs(x * 13 + y * 7)))
    center = np.array([x, y])
    lean = np.array([random.uniform(-6, 6), random.uniform(-6, 6)])
    top_polygon = [tuple(center + lean + (np.array(p) - center) * 0.78) for p in polygon]
    convex_brush([(px, py, base) for px, py in polygon], [(px, py, top) for px, py in top_polygon], 'hb_boulder', 'hb_boulder')
    # навершие - скол наискось
    cap = [tuple(center + lean + (np.array(p) - center) * 0.6) for p in polygon]
    convex_brush([(px, py, top) for px, py in top_polygon], [(px, py, top + 14) for px, py in cap], 'hb_boulder', 'hb_boulder')


def rock_element(data):
    points = data['points']
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    base = isl.ground_min(min(xs), min(ys), max(xs), max(ys)) - 6
    top = Z0 + data['height']
    if NAV:
        isl.add_prism(convex_order(points), base, top, 'clip_solid', 'clip_solid', isl.CAULK, True)
        return
    random = np.random.default_rng(int(abs(xs[0] * 11 + ys[0] * 17)))
    polygon = convex_order(points)
    for layer, (shrink, z0, z1) in enumerate(((1.0, base, top - 30), (0.72, top - 34, top), (0.4, top - 4, top + 18))):
        center = np.mean(np.array(polygon), axis=0)
        jittered = []
        for k, p in enumerate(polygon):
            jittered.append(tuple(center + (np.array(p) - center) * shrink * random.uniform(0.86, 1.04)))
            nxt = np.array(polygon[(k + 1) % len(polygon)])
            jittered.append(tuple(center + ((np.array(p) + nxt) / 2 - center) * shrink * random.uniform(0.96, 1.1)))
        if layer == 2 and random.random() < 0.4:
            continue
        isl.add_prism(convex_order(jittered), z0, z1, 'hb_boulder', 'hb_boulder', isl.CAULK, True)


def stilts(data):
    """вышка на сваях: четыре столба, настил, сруб с соломенной крышей, лестница."""
    x, y, size, floor = data['x'], data['y'], data['size'], Z0 + data['floor']
    posts = lay.stilt_posts(data)
    for px, py in posts:
        base = isl.ground_min(px - 9, py - 9, px + 9, py + 9) - 4
        frustum(px, py, 9, 8, base, floor + 70 if not NAV else floor, 'hb_bark' if not NAV else 'clip_solid', 'hb_log_end',
                sides=8, level=props.CASTER_FULL, caster=not NAV)
    if NAV:
        isl.add_box(x - size / 2, y - size / 2, floor, x + size / 2, y + size / 2, floor + 8, 'clip_solid')
        return
    isl.add_box(x - size / 2 - 6, y - size / 2 - 6, floor, x + size / 2 + 6, y + size / 2 + 6, floor + 8, 'hb_plank', 'hb_deck')
    inner = size - 20
    isl.add_box(x - inner / 2, y - inner / 2, floor + 8, x + inner / 2, y + inner / 2, floor + 58, 'hb_log', isl.CAULK)
    roof({'center': (x, y), 'size': (inner, inner), 'angle': 0, 'walls': 'log', 'roof': 'thatch', 'ridge': 50},
         np.array([1.0, 0.0]), np.array([0.0, 1.0]), floor + 58)
    # лестница к настилу (с юга)
    for side in (-1, 1):
        profile_prism((x + side * 12, y - size / 2 - 22), np.array([0.0, 1.0]), np.array([1.0, 0.0]),
                      [(-30, Z0 - 4), (-26, Z0 - 4), (14, floor + 8), (10, floor + 8)], 2.5, 'hb_bark', 'hb_bark',
                      level=props.CASTER_FULL)
    for step in range(1, 8):
        share = step / 8
        z = Z0 + (floor + 8 - Z0) * share
        y_step = y - size / 2 - 22 - 28 + 40 * share
        isl.add_box(x - 12, y_step - 1.5, z - 1.5, x + 12, y_step + 1.5, z + 1.5, 'hb_bark', 'hb_bark')


# ================================================================ врата (телепорты)

def gate_oval(x, y, facing, z_bottom, width, height):
    """светящийся овал врат: тонкий браш, рисунок овала ложится на лицевые грани (сложение -
    чёрное прозрачно)."""
    angle = math.radians(facing)
    normal = np.array([math.cos(angle), math.sin(angle)])
    side = np.array([-normal[1], normal[0]])
    half_w = width / 2
    corners = [np.array([x, y]) + side * half_w + normal * 2, np.array([x, y]) - side * half_w + normal * 2,
               np.array([x, y]) - side * half_w - normal * 2, np.array([x, y]) + side * half_w - normal * 2]
    brush = FitBrush(True)
    z0, z1 = z_bottom, z_bottom + height
    for sign in (1, -1):
        face_points = [np.array([*(np.array([x, y]) + normal * 2 * sign + side * s * half_w), z]) for s in (1, -1) for z in (z0, z1)]
        face_normal = np.array([normal[0] * sign, normal[1] * sign, 0.0])
        shift, scale_s, scale_t = fitted(face_points, face_normal)
        brush.face([tuple(face_points[0]), tuple(face_points[1]), tuple(face_points[2])], 'walker/hb_moongate_fx', shift,
                   scale_s, scale_t)
    for a, b in ((corners[0], corners[3]), (corners[1], corners[2])):
        brush.face([(a[0], a[1], z0), (b[0], b[1], z0), (a[0], a[1], z1)], 'walker/ao_side')
    brush.face([(0, 0, z0), (1, 0, z0), (0, 1, z0)], 'walker/ao_side')
    brush.face([(0, 0, z1), (1, 0, z1), (0, 1, z1)], 'walker/ao_side')
    isl.BRUSHES.append((brush, (x, y, (z0 + z1) / 2)))


def moongate(data):
    """лунные врата на площадке: мощёный ромб, круглый помост, светящийся овал."""
    x, y = data['x'], data['y']
    if not NAV:
        # мощёный ромб (квадрат под 45°); у врат гавани - мощёная площадь (quay)
        diamond = [(x + 170, y), (x, y + 170), (x - 170, y), (x, y - 170)]
        if data['name'] != 'gate_harbor':
            isl.add_prism(diamond, ground_under(diamond), Z0 + 2, 'hb_cobble', 'hb_stone', isl.CAULK, True)
        # помост: два круглых уступа по 6 (на шаг робота) с отвесными боками - на наклонной грани
        # pmove даёт роботу скорость вверх, и он не шагает на уступ
        frustum(x, y, 78, 78, Z0 - 6, Z0 + 6, 'hb_stone', 'hb_stone', sides=16, level=props.CASTER_FULL)
        frustum(x, y, 60, 60, Z0 + 6, Z0 + 12, 'hb_stone', 'hb_cobble', sides=16, level=props.CASTER_FULL)
        gate_oval(x, y, data['facing'], Z0 + 14, 112, 176)


# ================================================================ модели: деревья и корабли

def blob(mesh, material, center, radius, seed, squash=0.8, level=2, roughness=0.3):
    random = np.random.default_rng(seed)
    vertices, faces = props.icosphere(level)
    bumps = 1 + roughness * props.fbm(vertices * 2.2 + random.random(3) * 10, 3)
    points = vertices * bumps[:, None] * radius
    points[:, 2] *= squash
    points += np.array(center, float)
    normals = props.vertex_normals(points, faces)
    mesh.add(material, points, normals, faces)


def cone_tier(mesh, material, center, radius, height, seed, sides=14, droop=0.25):
    """ярус ели: зубчатый конус с нижней стороной."""
    random = np.random.default_rng(seed)
    cx, cy, cz = center
    ring = []
    for k in range(sides):
        angle = 2 * math.pi * k / sides + random.uniform(-0.1, 0.1)
        r = radius * (1.0 if k % 2 == 0 else random.uniform(0.7, 0.85))
        ring.append(np.array([cx + r * math.cos(angle), cy + r * math.sin(angle), cz - droop * height * (1 if k % 2 == 0 else 0.6)]))
    apex = np.array([cx, cy, cz + height])
    hub = np.array([cx, cy, cz + height * 0.12])
    for k in range(sides):
        a, b = ring[k], ring[(k + 1) % sides]
        props.triangle(mesh, material, a, b, apex)
        props.triangle(mesh, material, b, a, hub)


def pine(x, y, height, seed):
    random = np.random.default_rng(seed)
    base = isl.ground(x, y) - 4
    mesh = props.Mesh()
    trunk = height * lay.TRUNK_SHARE['pine']
    props.cylinder(mesh, 'hb_bark', (x, y, base), (x, y, base + height * 0.85), trunk, sides=8, caps=False, radius_end=trunk * 0.3)
    tiers = 6
    for tier in range(tiers):
        share = tier / tiers
        z = base + height * (0.3 + 0.62 * share)
        radius = height * (0.3 - 0.21 * share) * random.uniform(0.9, 1.08)
        cone_tier(mesh, 'hb_needles', (x + random.uniform(-3, 3), y + random.uniform(-3, 3), z), radius, height * 0.26,
                  seed + tier)
    return mesh, base


def oak(x, y, height, seed):
    random = np.random.default_rng(seed)
    base = isl.ground(x, y) - 4
    mesh = props.Mesh()
    trunk = height * lay.TRUNK_SHARE['oak']
    top = np.array([x, y, base + height * 0.48])
    props.cylinder(mesh, 'hb_bark', (x, y, base), tuple(top), trunk, sides=10, caps=False, radius_end=trunk * 0.7)
    crown_center = np.array([x, y, base + height * 0.68])
    for k in range(4):                        # ветви к кроне
        angle = 2 * math.pi * k / 4 + random.uniform(-0.4, 0.4)
        tip = crown_center + np.array([math.cos(angle) * height * 0.2, math.sin(angle) * height * 0.2, random.uniform(-10, 20)])
        props.cylinder(mesh, 'hb_bark', tuple(top - np.array([0, 0, 8])), tuple(tip), trunk * 0.45, sides=6, caps=False,
                       radius_end=trunk * 0.15)
    blob(mesh, 'hb_leaves', crown_center + np.array([0, 0, height * 0.06]), height * 0.26, seed, squash=0.75)
    for k in range(7):
        angle = 2 * math.pi * k / 7 + random.uniform(-0.3, 0.3)
        distance = height * random.uniform(0.18, 0.26)
        center = crown_center + np.array([math.cos(angle) * distance, math.sin(angle) * distance, random.uniform(-14, 22)])
        blob(mesh, 'hb_leaves', center, height * random.uniform(0.15, 0.2), seed + 10 + k, squash=0.8)
    return mesh, base


def dead_tree(x, y, height, seed):
    random = np.random.default_rng(seed)
    base = isl.ground(x, y) - 4
    mesh = props.Mesh()
    trunk = height * lay.TRUNK_SHARE['dead']

    def branch(start, direction, length, radius, depth):
        end = start + direction * length
        props.cylinder(mesh, 'hb_bark', tuple(start), tuple(end), radius, sides=6, caps=False, radius_end=radius * 0.55)
        if depth == 0:
            return
        for _ in range(random.integers(2, 4)):
            turn = random.normal(0, 0.6, 3)
            new = direction + turn
            new[2] = abs(new[2]) * 0.6 + 0.2
            new /= np.linalg.norm(new)
            branch(end - direction * length * random.uniform(0, 0.3), new, length * random.uniform(0.45, 0.7), radius * 0.55,
                   depth - 1)
    branch(np.array([x, y, base]), np.array([random.uniform(-0.08, 0.08), random.uniform(-0.08, 0.08), 1.0]), height * 0.55,
           trunk, 2)
    return mesh, base


def trees():
    for number, (x, y, kind, height) in enumerate(lay.TREES):
        trunk = height * lay.TRUNK_SHARE[kind]
        base = isl.ground_min(x - trunk, y - trunk, x + trunk, y + trunk) - 4
        frustum(x, y, trunk, trunk * 0.8, base, base + height * 0.5, 'clip_solid', 'clip_solid', sides=8, caster=False)
        if NAV:
            continue
        props._caster_pause[0] = True
        mesh, _ = {'pine': pine, 'oak': oak, 'dead': dead_tree}[kind](x, y, height, 1500 + number * 13)
        props._caster_pause[0] = False
        props.add_prop(f'tree_{number}', mesh)


def hull_mesh(mesh, length, beam, deck_z, keel_z, sheer, bow_rise, stern_rise, pointed_stern):
    """корпус в своих координатах (x вдоль, нос в +x): станции поперёк, борта досками."""
    stations = 22
    profile = []
    for index in range(stations + 1):
        u = index / stations
        x = (u - 0.5) * length
        # полуширина: острый нос, у когга корма шире
        shape = math.sin(math.pi * u) ** 0.55 if pointed_stern else (math.sin(math.pi * (0.25 + 0.75 * u)) ** 0.5)
        half = beam / 2 * shape
        top = deck_z + sheer * (2 * u - 1) ** 2 + bow_rise * max(0, u - 0.8) / 0.2 + stern_rise * max(0, 0.2 - u) / 0.2
        keel = keel_z + (deck_z - keel_z) * 0.55 * (abs(2 * u - 1) ** 3)
        profile.append((x, half, top, keel))
    rows = 6
    grid = []
    for x, half, top, keel in profile:
        column = []
        for row in range(rows + 1):
            share = row / rows                       # 0 - киль, 1 - планширь
            angle = share * math.pi / 2
            y = half * math.sin(angle) ** 0.8
            z = keel + (top - keel) * (1 - math.cos(angle)) ** 0.9
            column.append((x, y, z))
        grid.append(column)
    for side in (1, -1):
        for i in range(stations):
            for j in range(rows):
                a = np.array(grid[i][j]) * [1, side, 1]
                b = np.array(grid[i + 1][j]) * [1, side, 1]
                c = np.array(grid[i + 1][j + 1]) * [1, side, 1]
                d = np.array(grid[i][j + 1]) * [1, side, 1]
                if side > 0:
                    props.quad(mesh, 'hb_hull', a, b, c, d)
                else:
                    props.quad(mesh, 'hb_hull', a, d, c, b)
                # изнутри борта (видны сверху через палубу у фальшборта)
    # палуба (чуть ниже планширя) и внутренняя сторона фальшборта
    for i in range(stations):
        x0, half0, top0, _ = profile[i]
        x1, half1, top1, _ = profile[i + 1]
        deck0, deck1 = min(top0, deck_z + 2) - 8, min(top1, deck_z + 2) - 8
        props.quad(mesh, 'hb_deck', (x0, -half0 * 0.92, deck0), (x1, -half1 * 0.92, deck1), (x1, half1 * 0.92, deck1),
                   (x0, half0 * 0.92, deck0))
        for side in (1, -1):
            a = (x0, side * half0 * 0.95, top0)
            b = (x1, side * half1 * 0.95, top1)
            c = (x1, side * half1 * 0.92, deck1)
            d = (x0, side * half0 * 0.92, deck0)
            if side > 0:
                props.quad(mesh, 'hb_plank_dark', a, d, c, b)
            else:
                props.quad(mesh, 'hb_plank_dark', a, b, c, d)
    return profile


def sail_mesh(mesh, center, width, height, bulge, facing_x=True):
    """парус: выпуклая сетка с общими вершинами и сглаженными нормалями (иначе каждая клетка
    освещалась по своей плоской нормали, и парус выходил клетчатым), двусторонняя."""
    cx, cy, cz = center
    columns, rows = 10, 10
    points = []
    for j in range(rows + 1):
        for i in range(columns + 1):
            u, v = i / columns - 0.5, j / rows
            billow = bulge * (1 - (2 * u) ** 2) * math.sin(math.pi * min(1.0, v * 1.1))
            points.append((cx + billow, cy + u * width, cz - v * height))
    points = np.array(points, float)
    faces = []
    for j in range(rows):
        for i in range(columns):
            a = j * (columns + 1) + i
            b, c, d = a + 1, a + columns + 2, a + columns + 1
            faces += [(a, b, c), (a, c, d)]
    faces = np.array(faces)
    normals = props.vertex_normals(points, faces)
    mesh.add('hb_sail', points, normals, faces)
    mesh.add('hb_sail', points, -normals, faces[:, ::-1])


def ship(kind, length, seed):
    """корабль в своих координатах (вода на z = 0, нос в +x)."""
    random = np.random.default_rng(seed)
    mesh = props.Mesh()
    if kind == 'longship':
        beam, deck_z, keel_z = length * 0.2, 22, -24
        profile = hull_mesh(mesh, length, beam, deck_z, keel_z, 10, 60, 50, True)
        # штевни: изогнутые вверх нос (голова дракона) и корма
        for end, sign in ((length / 2, 1), (-length / 2, -1)):
            points = [np.array([end - sign * 10, 0, deck_z + 20])]
            for k in range(1, 7):
                t = k / 6
                points.append(np.array([end + sign * 18 * math.sin(t * 1.4), 0, deck_z + 20 + 70 * t]))
            for a, b in zip(points, points[1:]):
                props.cylinder(mesh, 'hb_hull', tuple(a), tuple(b), 7, sides=6, caps=False)
            head = points[-1]
            if sign > 0:              # голова дракона: морда вперёд, гребень
                props.cylinder(mesh, 'hb_hull', tuple(head), tuple(head + np.array([26, 0, -4])), 9, sides=6, radius_end=4)
                props.cylinder(mesh, 'hb_plank_dark', tuple(head + np.array([-4, 0, 6])), tuple(head + np.array([-12, 0, 22])),
                               3, sides=4, radius_end=1)
            else:
                props.cylinder(mesh, 'hb_hull', tuple(head), tuple(head + np.array([-14, 0, 10])), 6, sides=6, radius_end=2)
        # щиты вдоль бортов
        for k in range(9):
            x = (k - 4) * length * 0.08
            for side in (1, -1):
                index = int((x / length + 0.5) * 22)
                half, top = profile[index][1], profile[index][2]
                center = np.array([x, side * (half + 1), top - 6])
                props.cylinder(mesh, 'hb_plank_dark' if k % 2 else 'hb_iron', tuple(center), tuple(center + np.array([0, side * 3, 0])),
                               11, sides=8)
        mast_x, mast_h = 0, length * 0.75
        props.cylinder(mesh, 'hb_plank_dark', (mast_x, 0, deck_z - 10), (mast_x, 0, deck_z + mast_h), 5, sides=8, radius_end=3.5)
        props.cylinder(mesh, 'hb_plank_dark', (mast_x + 4, -length * 0.3, deck_z + mast_h - 16), (mast_x + 4, length * 0.3, deck_z + mast_h - 16),
                       3, sides=6)
        sail_mesh(mesh, (mast_x + 6, 0, deck_z + mast_h - 18), length * 0.56, mast_h * 0.62, 18)
        for end in (length * 0.48, -length * 0.46):
            props.cylinder(mesh, 'hb_rope', (mast_x, 0, deck_z + mast_h - 4), (end, 0, deck_z + 26), 0.9, sides=4, caps=False)
        return mesh
    small = kind == 'cog_small'
    beam, deck_z, keel_z = length * 0.3, 36, -30
    profile = hull_mesh(mesh, length, beam, deck_z, keel_z, 12, 20, 16, False)
    # надстройки: кормовая и носовая
    stern_x0, stern_x1 = -length * 0.5 + 14, -length * 0.5 + length * 0.26
    props.box(mesh, 'hb_plank', stern_x0, -beam * 0.36, deck_z - 4, stern_x1, beam * 0.36, deck_z + 44, top='hb_deck')
    props.box(mesh, 'hb_plank_dark', stern_x0 - 2, -beam * 0.38, deck_z + 44, stern_x1 + 2, beam * 0.38, deck_z + 52, top='hb_deck')
    if not small:
        bow_x0, bow_x1 = length * 0.5 - length * 0.2, length * 0.5 - 20
        props.box(mesh, 'hb_plank', bow_x0, -beam * 0.28, deck_z - 4, bow_x1, beam * 0.28, deck_z + 30, top='hb_deck')
    masts = [(length * 0.06, length * 0.9)] if small else [(length * 0.12, length * 0.92), (-length * 0.16, length * 0.66)]
    for mast_x, mast_h in masts:
        props.cylinder(mesh, 'hb_plank_dark', (mast_x, 0, deck_z - 10), (mast_x, 0, deck_z + mast_h), 6, sides=8, radius_end=4)
        # марс (площадка) на мачте
        props.cylinder(mesh, 'hb_plank_dark', (mast_x, 0, deck_z + mast_h * 0.86), (mast_x, 0, deck_z + mast_h * 0.86 + 10), 12,
                       sides=10)
        yard = mast_h * 0.8
        props.cylinder(mesh, 'hb_plank_dark', (mast_x + 6, -beam * 1.05, deck_z + yard), (mast_x + 6, beam * 1.05, deck_z + yard),
                       3, sides=6)
        sail_mesh(mesh, (mast_x + 8, 0, deck_z + yard - 2), beam * 1.9, yard * 0.66, 22)
        for end in (length * 0.52, -length * 0.5):
            props.cylinder(mesh, 'hb_rope', (mast_x, 0, deck_z + mast_h - 6), (end, 0, deck_z + 20), 0.9, sides=4, caps=False)
        for side in (1, -1):
            index = int((mast_x / length + 0.5) * 22)
            props.cylinder(mesh, 'hb_rope', (mast_x, 0, deck_z + mast_h * 0.84), (mast_x - 10, side * profile[index][1], profile[index][2]),
                           0.9, sides=4, caps=False)
    # бушприт и груз на палубе
    props.cylinder(mesh, 'hb_plank_dark', (length * 0.45, 0, deck_z + 16), (length * 0.66, 0, deck_z + 46), 4, sides=6, radius_end=2)
    for k in range(3 if small else 5):
        x = random.uniform(-length * 0.15, length * 0.25)
        y = random.uniform(-beam * 0.25, beam * 0.25)
        size = random.uniform(12, 18)
        props.box(mesh, 'hb_crate', x - size, y - size, deck_z - 8, x + size, y + size, deck_z - 8 + 2 * size)
    return mesh


def ships():
    if NAV:
        return
    for number, (kind, (x, y), heading, length) in enumerate(lay.SHIPS):
        props._caster_pause[0] = True
        mesh = ship(kind, length, 1600 + number)
        props._caster_pause[0] = False
        # поворот и перенос в мир: вода SEA_Z
        angle = math.radians(heading)
        rotation = np.array([[math.cos(angle), -math.sin(angle), 0], [math.sin(angle), math.cos(angle), 0], [0, 0, 1]])
        for part in mesh.parts.values():
            part[0] = [positions @ rotation.T + np.array([x, y, lay.SEA_Z - 4]) for positions in part[0]]
            part[1] = [normals @ rotation.T for normals in part[1]]
        props.add_prop(f'ship_{number}', mesh)


# ================================================================ расстановка

def layout():
    pads = {}
    for letter, x, y in lay.BEACONS:
        pads[letter] = (x, y, mb.beacon_pad(letter, x, y))
    builders = {'house': house, 'fence': fence, 'tower': tower, 'stack': stack, 'stone': standing_stone,
                'rock': rock_element, 'stilts': stilts}
    for kind, data in lay.ELEMENTS:
        builders[kind](data)
    if not NAV:
        center_plaza()
    cliffs()
    for data in lay.GATES:
        if data['kind'] == 'cave':
            cave(data)
        else:
            moongate(data)
    sea()
    quay()
    piers()
    trees()
    ships()
    if NAV:
        # море для навигации ботов - стена вдоль берега: в воду боты не идут
        for (x0, y0), (x1, y1) in zip(lay.SHORE, lay.SHORE[1:]):
            y0c, y1c = max(min(y0, lay.PLAY + 100), -lay.PLAY - 100), max(min(y1, lay.PLAY + 100), -lay.PLAY - 100)
            if abs(y0c - y1c) < 1:
                continue
            polygon = convex_order([(lay.shore_x(y0c) - 30, y0c), (lay.shore_x(y1c) - 30, y1c),
                                    (lay.shore_x(y1c) + 200, y1c), (lay.shore_x(y0c) + 200, y0c)])
            isl.add_prism(polygon, lay.SEA_FLOOR - 20, Z0 + 200, 'clip_solid', 'clip_solid', isl.CAULK, True)
    return pads


def center_plaza():
    """площадь вокруг маяка C: кольцо брусчатки (16 трапеций между радиусами 175 и 300)."""
    _, cx, cy = [b for b in lay.BEACONS if b[0] == 'c'][0]
    sides = 16
    for k in range(sides):
        a0, a1 = 2 * math.pi * k / sides, 2 * math.pi * (k + 1) / sides
        polygon = [(cx + 175 * math.cos(a0), cy + 175 * math.sin(a0)), (cx + 300 * math.cos(a0), cy + 300 * math.sin(a0)),
                   (cx + 300 * math.cos(a1), cy + 300 * math.sin(a1)), (cx + 175 * math.cos(a1), cy + 175 * math.sin(a1))]
        base = ground_under(polygon) - 4
        isl.add_prism(convex_order(polygon), base, Z0 + 2, 'hb_cobble', 'hb_stone', isl.CAULK, True)


def add_hull():
    """оболочка неба и туман как у других карт; невидимые стены - за скалами и пещерами, в море
    у края карты."""
    margin = 16
    low, high = isl.TERRAIN_BOTTOM - 64, 1700
    x0, x1, y0, y1 = -mb.HALF, mb.HALF, -mb.HALF, mb.HALF
    sky = isl.SKY_SHADER
    hull = [
        (x0 - margin, y0 - margin, low - margin, x1 + margin, y1 + margin, low, 'common/caulk'),
        (x0 - margin, y0 - margin, high, x1 + margin, y1 + margin, high + margin, sky),
        (x0 - margin, y0 - margin, low, x0, y1 + margin, high, sky),
        (x1, y0 - margin, low, x1 + margin, y1 + margin, high, sky),
        (x0, y0 - margin, low, x1, y0, high, sky),
        (x0, y1, low, x1, y1 + margin, high, sky),
    ]
    for bx0, by0, bz0, bx1, by1, bz1, shader in hull:
        isl.add_box(bx0, by0, bz0, bx1, by1, bz1, shader, shader, shader, detail=False)
    isl.add_box(x0, y0, low, x1, y1, high, 'fog', 'fog', 'fog')
    clip = 'common/clip'
    far_west = -lay.PLAY - lay.CAVE_DEPTH - 140
    far = lay.PLAY + 300
    east = mb.HALF - 120
    for bx0, by0, bx1, by1 in [(far_west, -far - 32, east, -far), (far_west, far, east, far + 32),
                               (far_west - 32, -far, far_west, far), (east, -far, east + 32, far)]:
        isl.add_box(bx0, by0, low, bx1, by1, high - 8, clip, clip, clip)


isl.add_hull = add_hull


def levelshot():
    """план сверху для меню: цветовая карта, постройки, море, врата, маяки, появление"""
    size = 512
    colormap = Image.open(os.path.join(isl.DATA, 'textures', 'walker', mb.COLORMAP + '.jpg')).convert('RGB')
    full = colormap.size[0]
    crop = int(full * lay.PLAY / mb.HALF)
    left = (full - crop) // 2
    picture = colormap.crop((left, left, left + crop, left + crop)).resize((size, size), Image.LANCZOS)
    draw = ImageDraw.Draw(picture)
    scale = size / (2 * lay.PLAY)
    project = lambda px, py: ((px + lay.PLAY) * scale, (lay.PLAY - py) * scale)
    sea_polygon = [project(x, max(min(y, lay.PLAY), -lay.PLAY)) for x, y in lay.SHORE]
    sea_polygon += [project(lay.PLAY, -lay.PLAY), project(lay.PLAY, lay.PLAY)]
    draw.polygon(sea_polygon, fill=(40, 76, 130))
    for y, length, width in lay.PIERS:
        draw.rectangle([project(lay.QUAY_X, y + width / 2), project(lay.QUAY_X + length, y - width / 2)], fill=(132, 104, 72))
    colors = {'house': (150, 100, 60), 'fence': (110, 84, 60), 'tower': (150, 146, 140), 'stack': (160, 120, 76),
              'stone': (150, 150, 150), 'rock': (130, 130, 132)}
    for kind, data in lay.ELEMENTS:
        if kind == 'stilts':
            continue
        draw.polygon([project(*p) for p in lay.footprint(kind, data)], fill=colors[kind])
    for x, y, kind, height in lay.TREES:
        radius = max(4, height * (lay.CROWN_SHARE[kind] or 0.1) * scale)
        cx, cy = project(x, y)
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(40, 84, 40) if kind != 'dead' else (90, 70, 50))
    for data in lay.GATES:
        cx, cy = project(*lay.gate_entry(data)) if data['kind'] == 'moongate' else project(-lay.PLAY + 12, data['y'])
        draw.ellipse((cx - 7, cy - 9, cx + 7, cy + 9), fill=(120, 170, 255), outline=(230, 240, 255))
    for _, x, y in lay.BEACONS:
        radius = lay.BEACON_RADIUS * scale
        cx, cy = project(x, y)
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(240, 240, 240), width=2)
    for sign, color in ((1, (60, 110, 230)), (-1, (220, 60, 50))):
        for x in lay.SPAWN_XS:
            cx, cy = project(x, lay.SPAWN_Y * sign)
            draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=color)
    path = os.path.join(isl.DATA, 'levelshots', mb.MAP + '.jpg')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    picture.save(path, quality=90)


mb.layout = layout
mb.levelshot = levelshot
original_write_props = props.write_props


def write_props(compile_dir):
    """модели, появление (отражение север-юг), телепорты, звуки моря, свет врат"""
    entities, rest = original_write_props(compile_dir)
    extra = []
    for team, sign in (('blue', 1), ('red', -1)):
        for x in lay.SPAWN_XS:
            sy = lay.SPAWN_Y * sign
            z = int(isl.ground(x, sy)) + 40
            angle = 270 if sign > 0 else 90
            for classname in (f'team_CTF_{team}spawn', f'team_CTF_{team}player', 'info_player_deathmatch'):
                extra.append({'classname': classname, 'origin': f'{x} {sy} {z}', 'angle': str(angle)})
    # телепорты: триггер (браш-сущность) у каждых врат, точка выхода у парных
    for data in lay.GATES:
        target = lay.gate(data['target'])
        (ex, ey), facing = lay.gate_exit(target)
        extra.append({'classname': 'misc_teleporter_dest', 'targetname': 'dest_' + data['name'],
                      'origin': f'{round(ex)} {round(ey)} {int(isl.ground(ex, ey)) + 40}', 'angle': str(facing)})
    teleporters = []
    for data in lay.GATES:
        x, y = lay.gate_entry(data)
        angle = math.radians(data['facing'])
        if data['kind'] == 'cave':
            box = (x - 30, y - 70, Z0 - 8, x + 30, y + 70, Z0 + 150)
        else:
            nx, ny = math.cos(angle), math.sin(angle)
            half_n, half_s = 12, 50
            box = (x - abs(nx) * half_n - abs(ny) * half_s, y - abs(ny) * half_n - abs(nx) * half_s, Z0 + 14,
                   x + abs(nx) * half_n + abs(ny) * half_s, y + abs(ny) * half_n + abs(nx) * half_s, Z0 + 180)
        brush = isl.Brush(False)
        bx0, by0, bz0, bx1, by1, bz1 = box
        for points in ([(bx0, by0, bz1), (bx1, by0, bz1), (bx0, by1, bz1)], [(bx0, by0, bz0), (bx1, by0, bz0), (bx0, by1, bz0)],
                       [(bx0, by0, bz0), (bx0, by1, bz0), (bx0, by0, bz1)], [(bx1, by0, bz0), (bx1, by1, bz0), (bx1, by0, bz1)],
                       [(bx0, by0, bz0), (bx1, by0, bz0), (bx0, by0, bz1)], [(bx0, by1, bz0), (bx1, by1, bz0), (bx0, by1, bz1)]):
            brush.face(points, 'common/trigger')
        teleporters.append(({'classname': 'trigger_teleport', 'target': 'dest_' + data['name']},
                            brush.text(((bx0 + bx1) / 2, (by0 + by1) / 2, (bz0 + bz1) / 2))))
        # свет врат
        lx, ly = (data['x'], data['y']) if data['kind'] == 'moongate' else (x + 40, y)
        extra.append({'classname': 'light', 'origin': f'{lx:g} {ly:g} {Z0 + 110}', 'light': '360', '_color': '0.45 0.65 1'})
    WRITE_BRUSH_ENTITIES[:] = teleporters
    # прибой вдоль берега и ветер у скал
    for y in range(-1700, 1701, 425):
        extra.append({'classname': 'target_speaker', 'origin': f'{int(lay.shore_x(y) + 60)} {y} {Z0 + 30}',
                      'noise': 'sound/world/sea_loop.wav', 'spawnflags': '1'})
    return entities + extra, rest


WRITE_BRUSH_ENTITIES = []
props.write_props = write_props
original_write_map = mb.write_map


def write_map(pads):
    """как у «Маяков», плюс worldspawn "sea" и браш-сущности телепортов в конце файла"""
    original_write_map(pads)
    path = os.path.join(isl.COMPILE, 'maps', mb.MAP + '.map')
    with open(path, encoding='ascii') as file:
        text = file.read()
    text = text.replace(f'"message" "{mb.TITLE}"', f'"message" "{mb.TITLE}"\n"sea" "1"', 1)
    for entity, brush_text in WRITE_BRUSH_ENTITIES:
        text += '{\n' + '\n'.join(f'"{key}" "{value}"' for key, value in entity.items()) + '\n' + brush_text + '\n}\n'
    with open(path, 'w', encoding='ascii', newline='\n') as file:
        file.write(text)
    print('teleporters:', len(WRITE_BRUSH_ENTITIES))


mb.write_map = write_map

if __name__ == '__main__':
    mb.main()
