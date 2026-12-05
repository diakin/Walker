"""Карта WALKER «Улей» (wk_hive) для захвата маяков (g_gametype 8), 05.12.2026.

python3 walker/tools/make_map_hive.py <данные игры> <папка компиляции .../quake*/basewalker>

Чужая планета в духе зергов StarCraft: пепельная равнина в кольце скал, ульи, шипы, споровые
башни, рёбра огромного скелета, кладки яиц. Вокруг ульев органический покров — слизь: на ней
любой робот идёт медленнее (60 %; bg_pmove.c, pm_creepScale; шейдер слизи — surfaceparm flesh).
Небо в бурой дымке, низкое рыжее солнце, бледная луна. Расстановка и баланс — hive_layout.py,
hive_balance.py; постройки и текстуры — make_hive_props.py.

Рельеф — сетка make_map_islands (треугольные призмы): треугольники в слизи получают шейдер
слизи (zg_creep), крутые — скалу. Слизь видна на цветовой карте рельефа мягким пятном (маска
hive_layout.creep_soft лежит внутри треугольников слизи), шейдер слизи добавляет прожилки.

Сборка: walker/tools/build_hive.sh <q3map> <bspc>. WALKER_NAV=1 — копия для навигации ботов:
мелкие неровности срезаны (иначе областей AAS слишком много, как у «Inferno»).
"""
import math, os, re, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_map_beacons as mb          # подключает make_map_islands (sys.argv) и make_props
import hive_layout as lay
import make_hive_props as hp
import make_spires_props as sp
import make_inferno_textures as itex
isl = mb.isl
props = mb.props

NAV = os.environ.get('WALKER_NAV') == '1'

mb.MAP = 'wk_hive'
mb.TITLE = 'Hive'
mb.SHADER_FILE = 'walker_hive'
mb.TERRAIN = 'terrain_hive'
mb.COLORMAP = 'hive_colormap'
mb.PLAY = lay.PLAY
mb.HALF = lay.HALF
mb.BASE_Z = lay.BASE_Z
mb.INTERMISSION = ('-1400 1500 520', '22 -40 0')
mb.AMBIENT = 14
mb.SUN_SHADOW = 0.5

isl.MAP_NAME = mb.MAP
isl.TERRAIN_SHADER = mb.TERRAIN
isl.HALF_X = isl.HALF_Y = lay.HALF
isl.PLAY_X = isl.PLAY_Y = lay.PLAY
isl.COARSE_CELL = 64
isl.CELL = 64

SUN = (1.0, 0.72, 0.48, 170, 220, 26)     # низкое рыжее солнце (q3map_sun)
WORLD_COLOR = '0.86 0.66 0.78'             # рассеянный свет: лиловато-рыжий
FOG_COLOR = (0.42, 0.30, 0.30)
FOG_DISTANCE = 7000
CREEP, ROCK = 'zg_creep', 'zg_rock'
SHEEN = {hp.CARAPACE: 0.45, hp.FLESH: 0.3}
GLINT = {hp.CARAPACE: 0.4, hp.FLESH: 0.35}

isl.SKY_SHADER = 'hive_sky'
isl.EXTRA_DEFINED.update({'textures/walker/hive_sky', 'textures/walker/hive_fog', f'textures/walker/{mb.TERRAIN}',
                          f'textures/walker/{CREEP}'})
isl.BAKED_SUN_SHADOW |= {hp.CARAPACE, hp.FLESH, hp.BONE, 'zg_boulder'}
isl.LIGHTMAP_SAMPLE_SIZE.update({ROCK: 16})
_original_scale = isl.texture_scale


def texture_scale(shader):
    name = shader.split('/')[-1]
    if name in (CREEP, mb.TERRAIN, ROCK):
        return 0.5
    return _original_scale(shader)


isl.texture_scale = texture_scale


# ================================================================ рельеф

def height_map():
    step = isl.CELL
    xs = np.arange(-lay.HALF, lay.HALF + 1, step, dtype=float)
    ys = np.arange(-lay.HALF, lay.HALF + 1, step, dtype=float)
    grid_x, grid_y = np.meshgrid(xs, ys)
    height = lay.height(grid_x, grid_y)
    if NAV:
        field = np.abs(height - lay.BASE_Z) < 12
        height = np.where(field, lay.BASE_Z, height)
        height = np.round(height / 8) * 8
    height = np.round(height * 4) / 4
    return xs, ys, height


isl.height_map = height_map


def terrain_shader(points):
    a, b, c = [np.array(point, dtype=float) for point in points]
    normal = np.cross(b - a, c - a)
    normal /= np.linalg.norm(normal)
    if abs(normal[2]) < 0.72:
        return ROCK
    center = (a + b + c) / 3
    corners = np.array([a[:2], b[:2], c[:2], center[:2]])
    if lay.creep(corners[:, 0], corners[:, 1]).any():
        return CREEP
    return mb.TERRAIN


isl.terrain_shader = terrain_shader


def hive_colormap():
    """пепел: бурый с лиловым, светлее на буграх; слизь — тёмно-лиловое мягкое пятно с
    красноватым краем; скалы за полем темнее."""
    from scipy.ndimage import gaussian_filter
    size = isl.COLORMAP_SIZE
    span = 2 * lay.HALF
    pixel = span / size
    coords_x = -lay.HALF + (np.arange(size) + 0.5) * pixel
    coords_y = lay.HALF - (np.arange(size) + 0.5) * pixel
    world_x, world_y = np.meshgrid(coords_x, coords_y)
    height = isl.terrain_height_at(world_x, world_y)
    variety = isl.normalize(isl.fft_noise(0, 1.7, 941, (size, size)))
    jitter = isl.fft_noise(0, 1.6, 942, (size, size))
    ash_light = np.array([168, 140, 128])
    ash_dark = np.array([118, 92, 92])
    color = ash_dark + (ash_light - ash_dark) * variety[..., None]
    rock = isl.sample_tiled(TEXTURES[ROCK], world_x, world_y, 256, pixel)
    outside = lay.polygon_distance(lay.OUTLINE, world_x, world_y)
    above = isl.soft(-40, 120, outside + 40 * jitter) * isl.soft(20, 120, height - lay.BASE_Z)
    color = color * (1 - above[..., None]) + rock * above[..., None]
    creep = lay.creep_soft(world_x, world_y)
    creep = gaussian_filter(creep, 1.2)
    creep_color = np.array([92, 44, 84]) * (0.85 + 0.3 * isl.normalize(gaussian_filter(jitter, 2)))[..., None]
    rim = np.clip(1 - np.abs(creep - 0.35) / 0.3, 0, 1) * 0.5
    color = color * (1 - creep[..., None]) + creep_color * creep[..., None]
    color = color * (1 - rim[..., None] * 0.3) + np.array([140, 60, 70]) * rim[..., None] * 0.3
    color *= (0.92 + 0.1 * isl.normalize(gaussian_filter(jitter, 3)))[..., None]
    return isl.to_image(color)


isl.make_colormap = hive_colormap


# ================================================================ текстуры, небо

TEXTURES = {}


def sun_vector():
    azimuth, elevation = math.radians(SUN[4]), math.radians(SUN[5])
    return np.array([math.cos(elevation) * math.cos(azimuth), math.cos(elevation) * math.sin(azimuth), math.sin(elevation)])


def tex_pad(letter, seed):
    """площадка маяка: костяной круг, кольцо, буква."""
    image = hp.tex_bone(seed, 256)
    draw = ImageDraw.Draw(image)
    draw.ellipse((12, 12, 244, 244), outline=(90, 220, 255), width=10)
    draw.ellipse((36, 36, 220, 220), outline=(150, 235, 255), width=3)
    font = ImageFont.truetype(isl.FONT_TITLE, 130)
    draw.text((128, 132), letter, font=font, fill=(250, 244, 230), anchor='mm')
    return image


def make_textures():
    rock = itex.rock(31, ((44, 30, 36), (82, 58, 62), (118, 88, 86), (150, 118, 110)), 512)
    TEXTURES[ROCK] = rock
    if NAV:
        return
    env = sp.tex_env([(sun_vector(), (1.0, 0.78, 0.55), 0.9, 0.24)])
    glint = sp.tex_env([(sun_vector(), (1.0, 0.85, 0.65), 1.0, 0.14)], dark=True)
    images = {
        ROCK: rock, 'zg_boulder': rock, CREEP: hp.tex_creep(), 'zg_ground': hp.tex_ground_detail(),
        hp.CARAPACE: hp.tex_carapace(), hp.FLESH: hp.tex_flesh(), hp.BONE: hp.tex_bone(), hp.GLOW: hp.tex_glow(),
        hp.EGG: hp.tex_egg(), 'zg_env': env, 'zg_glint': glint,
    }
    for name, image in images.items():
        isl.save_texture(f'textures/walker/{name}', image)
    for index, letter in enumerate('ABCDE'):
        isl.save_texture(f'textures/walker/zg_beacon_{letter.lower()}', tex_pad(letter, 600 + index))
    isl.save_texture('textures/walker/macro', isl.tex_macro(131))


def sky_color(direction):
    """бурая дымка у горизонта, к зениту тёмно-лиловая; облака пепла; рыжее солнце;
    бледная луна."""
    elevation = direction[..., 2]
    up = np.clip(elevation, 0, 1)[..., None]
    horizon = np.array([176, 120, 104])
    zenith = np.array([46, 26, 48])
    color = horizon * (1 - up ** 0.45) + zenith * up ** 0.45
    color = np.where(elevation[..., None] < 0, horizon * 0.8, color)
    local = np.random.default_rng(91)
    clouds = np.zeros(direction.shape[:-1])
    for octave in range(6):
        frequency = 2.5 * 2 ** octave
        for _ in range(3):
            axis = local.normal(0, 1, 3); axis /= np.linalg.norm(axis)
            clouds += np.sin((direction @ axis) * frequency + local.random() * 6.28) / (1.7 ** octave)
    band = np.clip(1 - np.abs(elevation - 0.18) / 0.25, 0, 1)
    cover = np.clip((clouds - 0.1) * 0.9, 0, 1) * band
    color = color * (1 - cover[..., None] * 0.5) + np.array([70, 44, 48]) * cover[..., None] * 0.5
    lit = np.clip(direction @ sun_vector(), 0, 1)
    color += (cover * lit ** 4)[..., None] * np.array([120, 70, 40])
    closeness = np.clip(direction @ sun_vector(), 0, 1)
    color += np.array([255, 170, 90]) * (closeness ** 12 * 0.35 + closeness ** 400 * 2.0)[..., None]
    moon = np.array([-0.5, 0.55, 0.67]); moon /= np.linalg.norm(moon)
    angle = np.arccos(np.clip(direction @ moon, -1, 1))
    disc = np.clip((0.11 - angle) / 0.004, 0, 1)
    shade = np.clip(0.25 + 0.75 * (direction @ sun_vector() + 0.3), 0.15, 1)
    craters = 1.0
    color = color * (1 - disc[..., None]) + np.array([214, 196, 186]) * (shade * craters)[..., None] * disc[..., None]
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
        isl.save_texture(f'env/hive_sky_{suffix[texorder[axis]]}', Image.fromarray(sky_color(direction).astype(np.uint8)))


def add_hull():
    """оболочка неба, туман на всю карту, невидимые стены по квадрату поля (за скалами)."""
    margin = 16
    half = lay.HALF
    low, high = isl.TERRAIN_BOTTOM - 64, 1600
    sky = isl.SKY_SHADER
    for bx0, by0, bz0, bx1, by1, bz1, shader in [
            (-half - margin, -half - margin, low - margin, half + margin, half + margin, low, isl.CAULK),
            (-half - margin, -half - margin, high, half + margin, half + margin, high + margin, sky),
            (-half - margin, -half - margin, low, -half, half + margin, high, sky),
            (half, -half - margin, low, half + margin, half + margin, high, sky),
            (-half, -half - margin, low, half, -half, high, sky),
            (-half, half, low, half, half + margin, high, sky)]:
        isl.add_box(bx0, by0, bz0, bx1, by1, bz1, shader, shader, shader, detail=False)
    isl.add_box(-half, -half, low, half, half, high, 'hive_fog', 'hive_fog', 'hive_fog')
    clip = 'common/clip'
    wall, thickness = lay.PLAY, 32
    for bx0, by0, bx1, by1 in [(-wall - thickness, -wall - thickness, wall + thickness, -wall),
                               (-wall - thickness, wall, wall + thickness, wall + thickness),
                               (-wall - thickness, -wall, -wall, wall), (wall, -wall, wall + thickness, wall)]:
        isl.add_box(bx0, by0, low, bx1, by1, high - 8, clip, clip, clip)


isl.add_hull = add_hull


# ================================================================ постройки и маяки

def beacon_pad(letter, x, y):
    floor = isl.ground(x, y)
    pad = isl.polygon_regular(x, y, lay.BEACON_RADIUS, 24)
    bottom = isl.ground_min(x - lay.BEACON_RADIUS, y - lay.BEACON_RADIUS, x + lay.BEACON_RADIUS, y + lay.BEACON_RADIUS) - 8
    scale = 2 * lay.BEACON_RADIUS / 228
    shift = (128 - x / scale, 128 + y / scale)
    isl.add_prism(pad, bottom, floor + 3, f'zg_beacon_{letter}', ROCK, isl.CAULK, True, None, shift, scale)
    return floor + 3


def lod_prop(name, build):
    near = build(True)
    props._caster_pause[0] = 1
    far = build(False)
    props._caster_pause[0] = 0
    props.add_lod_prop(name, near, far)


def _merge_parts(mesh, names):
    """куски материалов names одним списком (позиции, нормали, грани со сквозной нумерацией)."""
    merged = [[], [], [], 0]
    for name in names:
        if name not in mesh.parts:
            continue
        positions, normals, faces, _ = mesh.parts[name]
        start = 0
        for block, block_normals, block_faces in zip(positions, normals, faces):
            merged[0].append(block)
            merged[1].append(block_normals)
            merged[2].append(block_faces - start + merged[3])
            merged[3] += len(block)
            start += len(block)
    return merged


def buildings():
    for index, item in enumerate(lay.BUILDINGS):
        kind = item[0]
        name = f'{kind}_{index}'
        if kind == 'hive':
            _, x, y, radius, top, turn = item
            base = isl.ground_min(x - radius, y - radius, x + radius, y + radius)
            lod_prop(name, lambda detail: hp.hive(x, y, base, radius, top, turn, detail))
        elif kind == 'spore':
            _, x, y, top, turn = item
            base = isl.ground_min(x - 30, y - 30, x + 30, y + 30)
            lod_prop(name, lambda detail: hp.spore(x, y, base, top, turn, detail))
        elif kind == 'spines':
            _, x, y, radius, count, turn = item
            base = isl.ground_min(x - radius, y - radius, x + radius, y + radius)
            lod_prop(name, lambda detail: hp.spines(x, y, base, radius, count, turn, detail))
        elif kind == 'ribs':
            _, x0, y0, x1, y1, top = item
            base = min(isl.ground(x0, y0), isl.ground(x1, y1))
            lod_prop(name, lambda detail: hp.ribs(x0, y0, x1, y1, base, top, detail))
        elif kind == 'eggs':
            _, x, y, count = item
            mesh = hp.eggs(x, y, isl.ground_min(x - 60, y - 60, x + 60, y + 60), count)
            props.add_prop(name, mesh)
        elif kind == 'rocks':
            _, x, y, top, radius = item
            mesh = props.rock_cluster((x, y, isl.ground(x, y)), top, radius, 700 + index, isl.ground_min)
            # свои имена материалов: rock и rockmoss есть в пакетах других карт (там другие картинки)
            mesh.parts = {'zg_boulder': _merge_parts(mesh, ('rock', 'rockmoss'))}
            mesh.uvs = {'zg_boulder': [None] * len(mesh.parts['zg_boulder'][0])}
            props.add_prop(name, mesh)
    for shape, data, top in lay.footprints():
        if shape == 'circle':
            x, y, radius = data
            base = isl.ground_min(x - radius, y - radius, x + radius, y + radius)
            isl.add_prism(isl.polygon_regular(x, y, radius - 2, 8), base - 16, base + top - 4, 'clip_solid', 'clip_solid', 'clip_solid')


# ================================================================ шейдеры

TERRAIN_SHADER_TEXT = """textures/walker/{name}
{{
	qer_editorimage textures/walker/{detail}.tga
{parms}	q3map_lightmapsamplesize 16
	{{
		map $lightmap
		rgbGen identity
	}}
	{{
		clampmap textures/walker/{colormap}.jpg
		blendFunc GL_DST_COLOR GL_ZERO
		rgbGen identity
		tcGen vector ( {sx:.8f} 0 0 ) ( 0 {sy:.8f} 0 )
		tcMod transform 1 0 0 1 0.5 0.5
	}}
	{{
		map textures/walker/{detail}.jpg
		blendFunc GL_DST_COLOR GL_SRC_COLOR
		tcGen vector ( {tile:.6f} 0 0 ) ( 0 {tile:.6f} 0 )
	}}
{extra}}}
"""

CREEP_SHEEN = """	{
		clampmap textures/walker/zg_env.jpg
		blendFunc GL_DST_COLOR GL_ONE
		tcGen environmentUp
		rgbGen const ( 0.25 0.25 0.25 )
	}
"""


def terrain_shaders():
    common = dict(colormap=mb.COLORMAP, sx=1.0 / (2 * lay.HALF), sy=-1.0 / (2 * lay.HALF))
    text = TERRAIN_SHADER_TEXT.format(name=mb.TERRAIN, detail='zg_ground', parms='', tile=1.0 / 192, extra='', **common)
    text += TERRAIN_SHADER_TEXT.format(name=CREEP, detail=CREEP, parms='\tsurfaceparm flesh\n', tile=1.0 / 256,
                                       extra=CREEP_SHEEN, **common)
    return text


def extra_shaders():
    r, g, b, intensity, azimuth, elevation = SUN
    return f"""textures/walker/hive_sky
{{
	qer_editorimage env/hive_sky_up.tga
	surfaceparm sky
	surfaceparm noimpact
	surfaceparm nolightmap
	surfaceparm nomarks
	q3map_sun {r} {g} {b} {intensity} {azimuth} {elevation}
	q3map_surfacelight 0
	skyparms env/hive_sky - -
}}
textures/walker/hive_fog
{{
	qer_editorimage textures/walker/zg_glow.tga
	surfaceparm trans
	surfaceparm nonsolid
	surfaceparm fog
	surfaceparm nolightmap
	surfaceparm nomarks
	fogparms ( {FOG_COLOR[0]:.3f} {FOG_COLOR[1]:.3f} {FOG_COLOR[2]:.3f} ) {FOG_DISTANCE}
}}
"""


def sheen(text):
    blocks = text.split('\ntextures/')
    out = []
    for block in blocks:
        head = block.split('\n', 1)[0].strip()
        for material, strength in SHEEN.items():
            if head.startswith(f'walker/v_{material}_lod') or head == f'walker/v_{material}':
                stage = (f"\t{{\n\t\tclampmap textures/walker/zg_env.jpg\n\t\tblendFunc GL_DST_COLOR GL_ONE\n"
                         f"\t\ttcGen environmentUp\n\t\trgbGen const ( {strength} {strength} {strength} )\n\t}}\n"
                         f"\t{{\n\t\tclampmap textures/walker/zg_glint.jpg\n\t\tblendFunc GL_SRC_ALPHA GL_ONE\n"
                         f"\t\ttcGen environmentUp\n\t\trgbGen exactVertex\n\t\talphaGen const {GLINT[material]}\n\t}}\n")
                marker = '\t\trgbGen exactVertex\n\t}\n'
                if marker in block:
                    block = block.replace(marker, marker + stage, 1)
                break
        out.append(block)
    return '\ntextures/'.join(out)


def emissive(text):
    blocks = text.split('\ntextures/')
    out = []
    for block in blocks:
        head = block.split('\n', 1)[0].strip()
        if re.match(r'walker/v_(zg_glow|zg_egg)(_lod|$)', head):
            block = block.replace('rgbGen exactVertex', 'rgbGen identity')
            block = block.replace('{\n', '{\n\tsurfaceparm nolightmap\n\treceiveNoShadows\n', 1)
        out.append(block)
    return '\ntextures/'.join(out)


# ================================================================ вывод

def write_map(pads):
    worldspawn = {'classname': 'worldspawn', 'message': mb.TITLE, 'ambient': str(mb.AMBIENT), '_color': WORLD_COLOR,
                  'gridsize': '128 128 128', '_blocksize': '0 0 0', 'barrier': '0', 'sunshadow': f'{mb.SUN_SHADOW:g}'}
    entities = []
    for letter, (x, y, z) in pads.items():
        entities.append({'classname': 'team_beacon', 'origin': f'{x} {y} {int(z)}', 'radius': str(lay.BEACON_RADIUS),
                         'letter': letter.upper()})
    for letter, (x, y, z) in pads.items():
        entities.append({'classname': 'target_location', 'origin': f'{x} {y} {int(z) + 40}', 'message': f'Beacon {letter.upper()}'})
    for team, angle in (('blue', 270), ('red', 90)):
        for x, y in lay.SPAWNS[team]:
            z = int(isl.ground(x, y)) + 40
            for classname in (f'team_CTF_{team}spawn', f'team_CTF_{team}player', 'info_player_deathmatch'):
                entities.append({'classname': classname, 'origin': f'{x} {y} {z}', 'angle': str(angle)})
    entities.append({'classname': 'info_player_intermission', 'origin': mb.INTERMISSION[0], 'angles': mb.INTERMISSION[1]})
    for x, y in ((0, 0), (-1000, 1000), (1000, -1000)):
        entities.append({'classname': 'target_speaker', 'origin': f'{x} {y} 160', 'noise': 'sound/world/wind_loop.wav', 'spawnflags': '1'})
    prop_entities, _ = props.write_props(isl.COMPILE)
    entities += prop_entities
    for x, y, z, intensity, color in hp.LIGHTS:
        entities.append({'classname': 'light', 'origin': f'{round(x)} {round(y)} {round(z)}', 'light': str(intensity),
                         '_color': f'{color[0]:.2f} {color[1]:.2f} {color[2]:.2f}'})
    lines = [f'// WALKER map {mb.MAP}, generated by walker/tools/' + os.path.basename(sys.argv[0]), '{']
    lines += [f'"{key}" "{value}"' for key, value in worldspawn.items()]
    for brush, inside in isl.BRUSHES:
        lines.append(brush.text(inside))
    lines.append('}')
    for entity in entities:
        lines.append('{')
        lines += [f'"{key}" "{value}"' for key, value in entity.items()]
        lines.append('}')
    path = os.path.join(isl.COMPILE, 'maps', mb.MAP + '.map')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='ascii', newline='\n') as file:
        file.write('\n'.join(lines) + '\n')
    print('brushes:', len(isl.BRUSHES), 'lights:', len(hp.LIGHTS), '->', path)


def levelshot():
    import hive_balance as balance
    grid_x, grid_y, level, kind, blocked, sight = balance.build()
    rgb = np.zeros(level.shape + (3,))
    rgb[...] = (60, 46, 46)
    rgb[kind >= 0] = (150, 124, 112)
    rgb[kind == 1] = (182, 156, 138)
    rgb[kind == 3] = (110, 54, 104)
    rgb[(sight - level > 30) & (kind >= 0)] = (70, 50, 60)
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
    make_textures()
    make_sky()
    isl.XS, isl.YS, isl.HEIGHTS = isl.height_map()
    print('height range:', isl.HEIGHTS.min(), isl.HEIGHTS.max())
    add_hull()
    isl.add_terrain()
    pads = {letter: (x, y, beacon_pad(letter, x, y)) for letter, (x, y) in lay.BEACONS.items()}
    buildings()
    if not NAV:
        isl.save_texture('textures/walker/' + mb.COLORMAP, isl.make_colormap(), quality=90)
    text = isl.SHADERS.replace('// WALKER map shaders: wk_islands', '// WALKER map shaders: ' + mb.MAP)
    text += terrain_shaders()
    text += isl.lightmapped_shaders() + sheen(emissive(isl.vertex_lit_shaders())) + extra_shaders()
    text = isl.mark_no_sun_shadow(text)
    mb.write_shaders(text)
    write_map(pads)
    if not NAV:
        levelshot()


if __name__ == '__main__':
    main()
