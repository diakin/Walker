#!/usr/bin/env python3
"""Запекание текстур орудий слотов: уникальная развёртка, потёртости, копоть (WALKER, 30.11.2026).

python3 walker/tools/bake_weapons.py <папка данных игры>

Запускается после make_robots.py и до make_material_pass.py (build_all.sh). Берёт все
models/robotweapons/*.glb (орудия и блоки стволов <id>_barrel.glb). До этого скрипта
орудия рисовались почти однотонными текстурами материалов (gunmetal, dark, paint, accent,
brass, glow_*), без износа. Здесь для каждого файла:

  1. все примитивы собираются в одну сетку, xatlas строит уникальную развёртку;
  2. каждая точка атласа получает точку на поверхности, нормаль и материал;
  3. цвет = цвет материала с лёгкой неравномерностью, затем:
       - затенение в углах и стыках (ambient occlusion, лучи через embree);
       - сколы краски на выпуклых рёбрах до голого металла, стёртые до блеска кромки
         металла, мелкие царапины;
       - грязь во вогнутых углах, пыль на верхних гранях;
       - у дульного среза: цвета побежалости на стволах (от нагрева) и копоть;
  4. атлас пишется в <файл>.jpg, маска классов <файл>_mask.tga (каналы как у
     make_material_pass.py: r - отражение умножением, g - сложением, b - блик, a - свечение;
     голый металл сколов блестит сильнее, грязь и копоть матовые);
  5. в GLB подменяются UV (вершины на швах развёртки дублируются), материалы ссылаются на
     шейдеры <файл>_metal / _paint / _glow, у каждого строка materialPass <файл>_pass;
     старые шейдеры материалов и их текстуры убираются.

Единицы орудий - единицы Quake (asset.extras.q3_scale 1); ось glTF Y - вверх, Z - вперёд
(к дулу). Дуло - узел tag_flash, у блока стволов (без тега) - его передний край.

Повторный запуск ничего не делает (материалы уже ссылаются на запечённые шейдеры).
Нужны: numpy, scipy, Pillow, xatlas, embreex.
"""
import json, os, re, struct, sys
import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial import cKDTree
import xatlas
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from embreex import rtcore_scene as rtcs
from embreex.mesh_construction import TriangleMesh

DATA = sys.argv[1]
# 01.12.2026: тот же запекатель для строительной техники карты «Стройка» (make_site_machines.py):
# папка моделей, файл шейдеров, разрешение и масштаб износа - из переменных окружения.
# WALKER_BAKE_SCALE - во сколько раз крупнее предмет, чем орудие: ширина сколов, дальность тени
# в углах, шаг шума, рельеф и надписи растут в столько же раз
WEAPON_DIR = os.environ.get('WALKER_BAKE_DIR', 'models/robotweapons')
FOLDER = os.path.join(DATA, WEAPON_DIR)
SHADER_FILE = os.path.join(DATA, os.environ.get('WALKER_BAKE_SHADER', 'scripts/walker_robots.shader'))
ENV_SHINE = 'models/players/walker/env_shine.jpg'
GLOW_WAVE = (0.9, 0.1, 0.0, 0.5)
SCALE = float(os.environ.get('WALKER_BAKE_SCALE', '1'))
# сколы, пятна сколов, царапины и кайма сколов (техника: 0,3 - машины в работе, но не разбиты)
CHIP_AMOUNT = float(os.environ.get('WALKER_BAKE_WEAR', '1'))
# слова шейдера в начале каждого блока (02.12.2026: статуям - receiveNoShadows, тени их не темнят)
KEYWORDS = ''.join(f'\t{word}\n' for word in os.environ.get('WALKER_BAKE_KEYWORDS', '').split())

RESOLUTION = int(os.environ.get('WALKER_BAKE_RESOLUTION', '1024'))  # атлас орудия; блок стволов - BARREL_RESOLUTION
BARREL_RESOLUTION = 512     # (30.11.2026: было 512 и 256 - в ангаре при приближении текстура расплывалась)
WEAR_UNIT = 0.07 * SCALE    # единицы Quake: ширина сколов и кантов (не зависит от размера атласа)
SUPERSAMPLE = int(os.environ.get('WALKER_BAKE_SUPERSAMPLE', '2'))   # 2x2 точки на тексель
AO_RAYS = 32
AO_DISTANCE = 3.0 * SCALE   # единицы Quake
RAY_OFFSET = 0.02 * SCALE

# цвета материалов - те же, что у make_robots.py (WEAPON_MATERIALS)
MATERIAL_COLORS = {'gunmetal': (84, 88, 92), 'dark': (36, 36, 38), 'bore': (30, 30, 32), 'barrel': (58, 60, 64), 'paint': (104, 110, 96), 'accent': (214, 168, 48),
                   'glow_cyan': (130, 235, 255), 'glow_red': (255, 70, 40), 'brass': (176, 128, 64),
                   # 01.12.2026: яркие орудия (SHMEL, ISKRA, KOPYO по образцу Pinata и Tulumbas):
                   # светлая крашеная сталь, красная краска, тёмная рама, жёлто-чёрная полоса,
                   # стекло линзы, свечение белое и синее
                   'steel_light': (178, 182, 186), 'red_paint': (196, 34, 30), 'frame': (60, 62, 68),
                   'hazard': (236, 182, 34), 'lens': (26, 44, 56), 'glow_white': (225, 248, 255), 'glow_blue': (80, 150, 255),
                   # 01.12.2026: строительная техника (make_site_machines.py)
                   'machine_yellow': (214, 162, 30), 'machine_orange': (210, 96, 30), 'paint_white': (216, 216, 208),
                   'chassis': (40, 40, 42), 'rubber': (30, 30, 30), 'chrome': (196, 200, 204), 'steel_bare': (128, 130, 132),
                   'interior': (56, 56, 58), 'seat': (30, 30, 32), 'grille': (26, 26, 28), 'glass_cab': (60, 80, 88),
                   'headlight': (236, 236, 228), 'tail_red': (176, 26, 22), 'lamp_amber': (228, 138, 24),
                   'track_steel': (72, 64, 56), 'dirt': (104, 86, 64), 'drum_inside': (92, 90, 86),
                   # 01.12.2026: бронзовая статуя «Стройки» (make_site_statue.py); 03.12.2026 - светлее, полированная
                   'bronze': (138, 94, 54)}
PAINTED = {'paint', 'accent', 'steel_light', 'red_paint', 'frame', 'hazard',
           'machine_yellow', 'machine_orange', 'paint_white', 'chassis', 'rubber', 'interior', 'seat', 'headlight',
           'tail_red', 'lamp_amber', 'dirt', 'drum_inside'}
METAL = {'gunmetal', 'dark', 'brass', 'barrel', 'lens', 'chrome', 'steel_bare', 'grille', 'track_steel', 'bronze'}
# 01.12.2026: износ материала техники (сколы, пятна, царапины, грязь в углах): резина, сиденья,
# стёкла фар и грунт в ковше без сколов краски
MATERIAL_WEAR = {'rubber': 0.0, 'interior': 0.1, 'seat': 0.0, 'dirt': 0.0, 'drum_inside': 0.0, 'headlight': 0.1,
                 'tail_red': 0.1, 'lamp_amber': 0.1, 'chrome': 0.3, 'glass_cab': 0.0, 'bronze': 0.0}
MUD_COLOR = np.array([92.0, 78.0, 58.0])
# яркие материалы изнашиваются меньше: сколы, грязь и пыль слабее, тень в углах светлее
BRIGHT = {'steel_light', 'red_paint', 'frame', 'hazard', 'lens', 'accent'}
BRIGHT_WEAR = 0.12
BRIGHT_AO_FLOOR = 0.62
HAZARD_DARK = np.array([30.0, 30.0, 32.0])
HAZARD_PERIOD = 1.1 * SCALE # единицы Quake: шаг жёлто-чёрных полос
BARRELS = {'gunmetal', 'dark', 'barrel'}    # могут быть стволами: побежалость у дула
# блик класса (как в шейдерах материалов make_robots.py: env_shine, alphaGen lightingSpecular)
SPECULAR = {'gunmetal': 0.75, 'dark': 0.65, 'brass': 0.6, 'barrel': 0.7, 'paint': 0.35, 'accent': 0.45,
            'steel_light': 0.55, 'red_paint': 0.55, 'frame': 0.45, 'hazard': 0.45, 'lens': 1.0,
            'machine_yellow': 0.5, 'machine_orange': 0.5, 'paint_white': 0.5, 'chassis': 0.3, 'rubber': 0.12,
            'chrome': 1.0, 'steel_bare': 0.6, 'interior': 0.15, 'seat': 0.2, 'grille': 0.3, 'headlight': 0.9,
            'tail_red': 0.8, 'lamp_amber': 0.8, 'track_steel': 0.35, 'dirt': 0.05, 'drum_inside': 0.1, 'bronze': 0.75}
# 30.11.2026: отражение окружения (r маски) у металла, как у металла роботов: без него металл
# оружия выглядел матовым рядом с роботом
REFLECTION = {'gunmetal': 0.22, 'dark': 0.16, 'brass': 0.2, 'barrel': 0.2, 'lens': 0.55, 'steel_light': 0.08, 'red_paint': 0.06,
              'chrome': 0.7, 'steel_bare': 0.25, 'headlight': 0.4, 'tail_red': 0.15, 'lamp_amber': 0.15,
              'machine_yellow': 0.05, 'machine_orange': 0.05, 'paint_white': 0.05,
              'bronze': 0.52}   # 03.12.2026: было 0,14 - металличность в шейдере 0,25, статуя выглядела матовой; 0,52 -> 0,95
BORE_COLOR = np.array([34.0, 33.0, 32.0])      # канал ствола у самого среза (05.12.2026)
# стволы (материал 'barrel', 30.11.2026): блик от взгляда, как у штока (rod_shader.py), но слабее -
# ствол не полирован: края темнее (минимум, степень), мягкий блеск и узкий блик (уровень, степень)
BARREL_EDGE = (0.45, 1.4)
BARREL_SHEEN = (0.24, 8)
BARREL_GLINT = (0.34, 18)
# рельеф (карта наклонов <id>_bump.tga, materialBump, 30.11.2026): кромки скруглены к выпуклым
# рёбрам, сколы краски чуть ниже краски, царапины - канавки; единицы Quake
EDGE_ROLL = 0.05 * SCALE
EDGE_ROLL_WIDTH = 0.16 * SCALE
PAINT_THICKNESS = 0.01 * SCALE
SCRATCH_DEPTH = 0.005 * SCALE
BARE_COLOR = np.array([172.0, 174.0, 172.0])
POLISHED_BRONZE = np.array([196.0, 150.0, 96.0])
BARE_METAL = (0.45, 0.0, 0.85)          # r, g, b маски у голого металла
GRIME_COLOR = np.array([38.0, 34.0, 28.0])
DUST_COLOR = np.array([128.0, 118.0, 100.0])
SOOT_COLOR = np.array([18.0, 17.0, 16.0])
HEAT_STRAW = np.array([128.0, 100.0, 62.0])
HEAT_BLUE = np.array([72.0, 78.0, 118.0])

COMPONENT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
WIDTH = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


# ================================================================ glb

def read_glb(path):
    data = open(path, 'rb').read()
    json_length = struct.unpack('<I', data[12:16])[0]
    document = json.loads(data[20:20 + json_length])
    offset = 20 + json_length
    bin_length = struct.unpack('<I', data[offset:offset + 4])[0]
    return document, data[offset + 8:offset + 8 + bin_length]


def accessor(document, binary, index):
    info = document['accessors'][index]
    view = document['bufferViews'][info['bufferView']]
    dtype = np.dtype(COMPONENT[info['componentType']])
    width = WIDTH[info['type']]
    start = view.get('byteOffset', 0) + info.get('byteOffset', 0)
    stride = view.get('byteStride', 0) or dtype.itemsize * width
    count = info['count']
    raw = np.frombuffer(binary, dtype=np.uint8, count=stride * (count - 1) + dtype.itemsize * width, offset=start)
    rows = np.lib.stride_tricks.as_strided(raw, shape=(count, dtype.itemsize * width), strides=(stride, 1))
    array = np.ascontiguousarray(rows).view(dtype)
    return array.reshape(count, width) if width > 1 else array.reshape(count)


def write_glb(path, document, binary):
    json_bytes = json.dumps(document, separators=(',', ':')).encode('utf-8')
    json_bytes += b' ' * (-len(json_bytes) % 4)
    binary = bytes(binary) + b'\0' * (-len(binary) % 4)
    total = 12 + 8 + len(json_bytes) + 8 + len(binary)
    with open(path, 'wb') as file:
        file.write(struct.pack('<III', 0x46546C67, 2, total))
        file.write(struct.pack('<II', len(json_bytes), 0x4E4F534A) + json_bytes)
        file.write(struct.pack('<II', len(binary), 0x004E4942) + binary)


def quat_matrix(quat):
    x, y, z, w = quat
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def node_matrix(node):
    if 'matrix' in node:
        return np.array(node['matrix'], dtype=float).reshape(4, 4).T
    matrix = np.eye(4)
    matrix[:3, :3] = quat_matrix(node.get('rotation', [0, 0, 0, 1])) * np.array(node.get('scale', [1, 1, 1]))[None, :]
    matrix[:3, 3] = node.get('translation', [0, 0, 0])
    return matrix


def world_matrices(document):
    result = {}
    def walk(index, parent):
        matrix = parent @ node_matrix(document['nodes'][index])
        result[index] = matrix
        for child in document['nodes'][index].get('children', []):
            walk(child, matrix)
    for root in document['scenes'][document.get('scene', 0)]['nodes']:
        walk(root, np.eye(4))
    return result


# ================================================================ шум

PERMUTATION = np.random.default_rng(17).permutation(256)
PERMUTATION = np.concatenate([PERMUTATION, PERMUTATION])
LATTICE = np.random.default_rng(18).random(256)


def value_noise(points):
    cell = np.floor(points).astype(np.int64)
    frac = points - cell
    fade = frac * frac * (3 - 2 * frac)
    cell &= 255
    result = 0.0
    for corner in range(8):
        offset = np.array([(corner >> 0) & 1, (corner >> 1) & 1, (corner >> 2) & 1])
        index = PERMUTATION[PERMUTATION[PERMUTATION[(cell[:, 0] + offset[0]) & 255] + ((cell[:, 1] + offset[1]) & 255)]
                            + ((cell[:, 2] + offset[2]) & 255)]
        weight = np.prod(np.where(offset[None, :] == 1, fade, 1 - fade), axis=1)
        result = result + weight * LATTICE[index]
    return result


def fbm(points, octaves=4, gain=0.5):
    total, amplitude, norm = 0.0, 1.0, 0.0
    for octave in range(octaves):
        total = total + amplitude * value_noise(points * (2 ** octave) + octave * 17.31)
        norm += amplitude
        amplitude *= gain
    return total / norm


def smoothstep(edge0, edge1, value):
    ratio = np.clip((value - edge0) / (edge1 - edge0), 0, 1)
    return ratio * ratio * (3 - 2 * ratio)


DECAL_CACHE = {}


def decal_image(decal):
    """картинка надписи или знака, RGBA, 32 точки на единицу Quake"""
    key = json.dumps(decal, sort_keys=True)
    if key in DECAL_CACHE:
        return DECAL_CACHE[key]
    from PIL import ImageDraw
    import stencil_text
    width = max(8, int(decal['width'] * 32 / SCALE))
    height = max(8, int(decal['height'] * 32 / SCALE))
    if decal['kind'] == 'triangle':
        canvas = Image.new('RGBA', (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        line = max(2, int(min(width, height) * 0.12))
        points = [(width / 2, line), (width - line, height - line), (line, height - line)]
        draw.polygon(points, outline=tuple(decal.get('color', (200, 30, 26))) + (255,), width=line)
        if decal.get('mark', True):
            bar = max(1, line // 2)
            draw.rectangle((width / 2 - bar, height * 0.38, width / 2 + bar, height * 0.66), fill=tuple(decal.get('color', (200, 30, 26))) + (255,))
            draw.rectangle((width / 2 - bar, height * 0.72, width / 2 + bar, height * 0.78), fill=tuple(decal.get('color', (200, 30, 26))) + (255,))
    else:
        canvas = Image.new('RGBA', (width, height), tuple(decal['background']) + (255,) if decal.get('background') else (0, 0, 0, 0))
        text = stencil_text.stencil_image(decal['lines'], (width, height), color=tuple(decal.get('color', (20, 20, 20))), alpha=255)
        canvas.alpha_composite(text)
    image = np.asarray(canvas).astype(float)
    DECAL_CACHE[key] = image
    return image


def material_class(name):
    if name.startswith('glass'):
        return 'glass'          # 01.12.2026: прозрачное стекло кабины, свой шейдер
    if name.startswith('glow'):
        return 'glow'
    if name == 'barrel':
        return 'barrel'         # свой шейдер с бликом от взгляда, не в общем проходе
    if name == 'bore':
        return 'bore'           # 05.12.2026: канал ствола - без освещения, не в общем проходе
    return 'paint' if name in PAINTED else 'metal'


# ================================================================ одно орудие

class Weapon:
    def __init__(self, file):
        self.file = file
        self.name = file[:-len('.glb')]
        self.path = os.path.join(FOLDER, file)
        self.resolution = BARREL_RESOLUTION if self.name.endswith('_barrel') else RESOLUTION
        self.document, self.binary = read_glb(self.path)

    def baked(self):
        return any(material.get('extras', {}).get('q3_shader', '').startswith(f'{WEAPON_DIR}/{self.name}_')
                   for material in self.document['materials'])

    def collect(self):
        document, binary = self.document, self.binary
        matrices = world_matrices(document)
        positions, normals, faces, face_material = [], [], [], []
        self.primitives = []
        vertex_base = face_base = 0
        self.muzzle = None
        for node_index, node in enumerate(document['nodes']):
            if node.get('name') == 'tag_flash':
                self.muzzle = matrices[node_index][2, 3]
            if 'mesh' not in node:
                continue
            matrix = matrices[node_index]
            normal_matrix = np.linalg.inv(matrix[:3, :3]).T
            for primitive_index, primitive in enumerate(document['meshes'][node['mesh']]['primitives']):
                attributes = primitive['attributes']
                local = accessor(document, binary, attributes['POSITION']).astype(float)
                normal = accessor(document, binary, attributes['NORMAL']).astype(float)
                if 'indices' in primitive:
                    index = accessor(document, binary, primitive['indices']).astype(np.int64).reshape(-1, 3)
                else:
                    index = np.arange(len(local)).reshape(-1, 3)
                world = local @ matrix[:3, :3].T + matrix[:3, 3]
                world_normal = normal @ normal_matrix.T
                world_normal /= np.linalg.norm(world_normal, axis=1, keepdims=True) + 1e-12
                positions.append(world); normals.append(world_normal)
                faces.append(index + vertex_base)
                face_material += [primitive['material']] * len(index)
                self.primitives.append({'mesh': node['mesh'], 'primitive': primitive_index, 'first_face': face_base,
                                        'faces': len(index), 'first_vertex': vertex_base, 'local': local, 'normal': normal})
                vertex_base += len(local)
                face_base += len(index)
        self.positions = np.concatenate(positions)
        self.normals = np.concatenate(normals)
        self.faces = np.concatenate(faces)
        self.face_material = np.array(face_material)
        self.material_names = [material['name'] for material in document['materials']]
        extras = document.get('asset', {}).get('extras', {})
        if self.muzzle is None:
            # техника (01.12.2026): дула нет - ни копоти, ни побежалости
            self.muzzle = np.inf if extras.get('walker_no_muzzle') else self.positions[:, 2].max()
        self.ground_dirt = float(extras.get('walker_ground_dirt', 0.0))

    def unwrap(self):
        welded_index = np.zeros(len(self.positions), dtype=np.int64)
        welded_positions = []
        base = 0
        for primitive in self.primitives:
            first, count = primitive['first_vertex'], len(primitive['local'])
            keys = np.round(self.positions[first:first + count] * 2e3).astype(np.int64)
            unique, inverse = np.unique(keys, axis=0, return_inverse=True)
            inverse = inverse.reshape(-1)
            representative = np.zeros(len(unique), dtype=np.int64)
            representative[inverse] = np.arange(count)
            welded_positions.append(self.positions[first + representative])
            welded_index[first:first + count] = inverse + base
            base += len(unique)
        welded_positions = np.concatenate(welded_positions).astype(np.float32)
        atlas = xatlas.Atlas()
        atlas.add_mesh(welded_positions, welded_index[self.faces].astype(np.uint32))
        chart_options = xatlas.ChartOptions()
        chart_options.max_iterations = 4
        chart_options.normal_deviation_weight = 4.0
        pack_options = xatlas.PackOptions()
        pack_options.resolution = self.resolution
        pack_options.padding = 4
        pack_options.bilinear = True
        atlas.generate(chart_options, pack_options)
        vmapping, atlas_faces, atlas_uv = atlas[0]
        assert len(atlas_faces) == len(self.faces), 'xatlas changed the face count'
        assert np.all(welded_index[self.faces[:, 0]] == vmapping[atlas_faces[:, 0]]), 'xatlas changed the face order'
        self.atlas_faces = atlas_faces.astype(np.int64)
        self.atlas_uv = atlas_uv.astype(float)
        self.texel = 1.0 / atlas.texels_per_unit
        print(f'  {self.name}: {len(self.faces)} faces, charts {atlas.chart_count}, utilization {atlas.utilization:.2f}, '
              f'{atlas.texels_per_unit:.1f} texels per unit')

    def rasterize(self):
        size = self.resolution * SUPERSAMPLE
        face_map = np.full((size, size), -1, dtype=np.int64)
        bary_map = np.zeros((size, size, 3))
        corners = self.atlas_uv[self.atlas_faces] * size
        for face, triangle in enumerate(corners):
            low = np.clip(np.floor(triangle.min(axis=0)).astype(int), 0, size - 1)
            high = np.clip(np.ceil(triangle.max(axis=0)).astype(int), 0, size)
            if high[0] <= low[0] or high[1] <= low[1]:
                continue
            grid_y, grid_x = np.mgrid[low[1]:high[1], low[0]:high[0]] + 0.5
            (x0, y0), (x1, y1), (x2, y2) = triangle
            area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
            if abs(area) < 1e-9:
                continue
            weight1 = ((grid_x - x0) * (y2 - y0) - (x2 - x0) * (grid_y - y0)) / area
            weight2 = ((x1 - x0) * (grid_y - y0) - (grid_x - x0) * (y1 - y0)) / area
            weight0 = 1 - weight1 - weight2
            inside = (weight0 >= -1e-6) & (weight1 >= -1e-6) & (weight2 >= -1e-6)
            rows, cols = grid_y[inside].astype(int), grid_x[inside].astype(int)
            face_map[rows, cols] = face
            bary_map[rows, cols] = np.stack([weight0[inside], weight1[inside], weight2[inside]], axis=-1)
        covered = face_map >= 0
        self.sample_rows, self.sample_cols = np.nonzero(covered)
        faces = face_map[covered]
        bary = bary_map[covered]
        corner_index = self.faces[faces]
        self.sample_material = np.array(self.material_names)[self.face_material[faces]]
        self.sample_position = np.einsum('nk,nkd->nd', bary, self.positions[corner_index])
        normal = np.einsum('nk,nkd->nd', bary, self.normals[corner_index])
        self.sample_normal = normal / (np.linalg.norm(normal, axis=1, keepdims=True) + 1e-12)
        triangle = self.positions[corner_index]
        face_normal = np.cross(triangle[:, 1] - triangle[:, 0], triangle[:, 2] - triangle[:, 0])
        self.sample_face_normal = face_normal / (np.linalg.norm(face_normal, axis=1, keepdims=True) + 1e-12)

    def ambient_occlusion(self):
        scene = rtcs.EmbreeScene()
        TriangleMesh(scene, self.positions[self.faces].astype(np.float32))
        count = len(self.sample_position)
        rng = np.random.default_rng(21)
        normal = self.sample_normal
        helper = np.where(np.abs(normal[:, 2:3]) < 0.9, np.array([[0, 0, 1.0]]), np.array([[1.0, 0, 0]]))
        tangent = np.cross(helper, normal)
        tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
        bitangent = np.cross(normal, tangent)
        origin = (self.sample_position + self.sample_face_normal * RAY_OFFSET).astype(np.float32)
        visible = np.zeros(count)
        for ray in range(AO_RAYS):
            u1 = (ray + rng.random(count)) / AO_RAYS
            u2 = rng.random(count)
            radius, angle = np.sqrt(u1), 2 * np.pi * u2
            direction = (tangent * (radius * np.cos(angle))[:, None] + bitangent * (radius * np.sin(angle))[:, None]
                         + normal * np.sqrt(1 - u1)[:, None]).astype(np.float32)
            result = scene.run(origin, direction, output=1)
            distance = result['tfar']
            hit = (result['geomID'] >= 0) & (distance < AO_DISTANCE)
            visible += np.where(hit, (distance / AO_DISTANCE) ** 0.7, 1.0)
        self.sample_ao = visible / AO_RAYS

    def edges(self):
        """расстояние до ближайшего выпуклого и вогнутого острого ребра."""
        keys = np.round(self.positions * 2e3).astype(np.int64)
        _, vertex_id = np.unique(keys, axis=0, return_inverse=True)
        faces = vertex_id.reshape(-1)[self.faces]
        triangle = self.positions[self.faces]
        face_normal = np.cross(triangle[:, 1] - triangle[:, 0], triangle[:, 2] - triangle[:, 0])
        face_area = np.linalg.norm(face_normal, axis=1)
        valid = face_area > 1e-8
        face_normal = face_normal / (face_area[:, None] + 1e-12)
        centroid = triangle.mean(axis=1)
        edge_faces = {}
        for face in np.nonzero(valid)[0]:
            for corner in range(3):
                first, second = faces[face, corner], faces[face, (corner + 1) % 3]
                edge_faces.setdefault((min(first, second), max(first, second)), []).append((face, corner))
        convex_points, concave_points = [], []
        step = max(self.texel * 0.7, 0.02)
        for users in edge_faces.values():
            if len(users) != 2:
                continue
            (face_a, corner_a), (face_b, _) = users
            if np.dot(face_normal[face_a], face_normal[face_b]) > 0.82:
                continue
            start = self.positions[self.faces[face_a, corner_a]]
            end = self.positions[self.faces[face_a, (corner_a + 1) % 3]]
            steps = max(2, int(np.linalg.norm(end - start) / step))
            points = start[None, :] + (end - start)[None, :] * np.linspace(0, 1, steps)[:, None]
            convex = np.dot(centroid[face_b] - centroid[face_a], face_normal[face_a]) < 0
            (convex_points if convex else concave_points).append(points)
        def distance_to(points):
            if not points:
                return np.full(len(self.sample_position), 1e3)
            distance, _ = cKDTree(np.concatenate(points)).query(self.sample_position, k=1, workers=-1)
            return distance
        self.sample_convex = distance_to(convex_points)
        self.sample_concave = distance_to(concave_points)

    def compose(self):
        """цвет и маска классов в точках выборки."""
        normal = self.sample_normal
        position = self.sample_position / SCALE     # шум - в масштабе орудия
        texel = WEAR_UNIT       # ширины износа - в единицах Quake, сглаживание - не уже текселя
        material = self.sample_material
        painted = np.isin(material, list(PAINTED))
        metal = np.isin(material, list(METAL))
        glowing = np.char.startswith(material.astype(str), 'glow')
        barrel = np.isin(material, list(BARRELS))
        # шум в единицах Quake: орудия - десятки единиц, сколы - доли единицы
        chip_noise = fbm(position * 2.2, 4)
        wide_noise = fbm(position * 0.35 + 3.1, 3)
        mottle = fbm(position * 0.9 + 7.7, 4) - 0.5
        grain = fbm(position * 9.0, 2) - 0.5

        # сколы краски на выпуклых рёбрах: ширина пляшет, местами сколов нет совсем
        width = texel * (0.8 + 5.0 * np.clip(chip_noise - 0.35, 0, 1) * 2.2) * (0.4 + wide_noise)
        soft = max(self.texel, texel * 0.5) * 1.2
        convex, concave = self.sample_convex, self.sample_concave
        chips = smoothstep(0.0, 1.0, (width - self.sample_convex) / soft) * smoothstep(0.34, 0.50, chip_noise)
        # пятна сколов на плоскостях (удары, следы креплений)
        spots = smoothstep(0.66, 0.72, fbm(position * 1.4 + 11.0, 4)) * smoothstep(0.40, 0.60, wide_noise)
        edge_light = np.exp(-self.sample_convex / (texel * 1.6))
        crevice = np.exp(-self.sample_concave / (texel * 3.0)) * (0.5 + 0.5 * wide_noise)
        scratch_field = value_noise(position * np.array([5.0, 0.8, 5.0]) + 5.0)
        scratch = smoothstep(0.014, 0.0, np.abs(scratch_field - 0.5)) * smoothstep(0.5, 0.72, value_noise(position * 0.3 + 9.0))
        scratch_long = smoothstep(0.012, 0.0, np.abs(value_noise(position * np.array([0.6, 4.5, 0.4]) + 2.0) - 0.5)) \
            * smoothstep(0.55, 0.75, value_noise(position * 0.25 + 4.0))
        scratch = np.clip(scratch + scratch_long, 0, 1)
        dust = smoothstep(0.5, 0.95, normal[:, 1]) * (0.3 + 0.7 * fbm(position * 1.1 + 4.4, 3))
        # у дула: копоть на последних единицах, побежалость стволов дальше
        to_muzzle = self.muzzle - self.sample_position[:, 2]
        soot = np.exp(-np.clip(to_muzzle, 0, None) / 1.6) * (0.55 + 0.45 * fbm(position * 1.8 + 6.0, 3))
        soot *= ~glowing
        heat = smoothstep(6.0, 1.5, to_muzzle) * barrel * (0.7 + 0.3 * wide_noise)
        heat_blue = smoothstep(3.0, 0.8, to_muzzle) * barrel

        base = np.array([MATERIAL_COLORS.get(name, (128, 128, 128)) for name in material], dtype=float)
        bright = np.isin(material, list(BRIGHT))
        wear = np.where(bright, BRIGHT_WEAR, 1.0) * np.array([MATERIAL_WEAR.get(name, 1.0) for name in material])
        chips, spots, crevice, dust = chips * wear, spots * wear, crevice * wear, dust * wear
        scratch, soot = scratch * wear, soot * np.where(bright, 0.4, 1.0)
        chips, spots, scratch = chips * CHIP_AMOUNT, spots * CHIP_AMOUNT, scratch * CHIP_AMOUNT
        # жёлто-чёрные полосы по диагонали (на любой грани)
        hazard = material == 'hazard'
        if hazard.any():
            phase = (self.sample_position[hazard] @ np.array([1.0, 1.0, 1.0])) / HAZARD_PERIOD
            stripe = smoothstep(0.46, 0.54, np.abs((phase % 1.0) - 0.5) * 2)
            base[hazard] = base[hazard] * stripe[:, None] + HAZARD_DARK * (1 - stripe[:, None])
        color = base * (1 + (0.16 * mottle[:, None] + 0.08 * grain[:, None])
                        * np.where(material == 'bronze', 0.25, np.where(bright, 0.4, 1.0))[:, None])   # бронза ровнее (03.12.2026)
        color = self.apply_decals(color, self.sample_position, normal)
        # побежалость: соломенная дальше, синеватая у самого дула
        color = color * (1 - 0.35 * heat[:, None]) + HEAT_STRAW * 0.35 * heat[:, None]
        color = color * (1 - 0.40 * heat_blue[:, None]) + HEAT_BLUE * 0.40 * heat_blue[:, None]
        bare = np.where(painted, np.clip(chips + spots * 0.8 + scratch * 0.7, 0, 1),
                        np.where(metal, np.clip(edge_light * 0.75 + scratch * 0.8, 0, 1), 0))
        bare_color = BARE_COLOR * (0.85 + 0.3 * grain[:, None])
        # натёртая бронза на кромках - светлая бронза, не серая сталь (статуя «Стройки»)
        polished = material == 'bronze'
        bare_color[polished] = POLISHED_BRONZE * (0.96 + 0.08 * grain[polished, None])   # 03.12.2026: ровнее, литьё полировано
        color = color * (1 - bare[:, None]) + bare_color * bare[:, None]
        # тёмная кайма вокруг сколов краски (край краски)
        rim = np.clip(smoothstep(0.0, 1.0, (width * 1.8 - self.sample_convex) / soft) - chips, 0, 1) * painted * wear * CHIP_AMOUNT
        color *= (1 - 0.35 * rim[:, None])
        color = color * (1 - 0.55 * crevice[:, None]) + GRIME_COLOR * 0.55 * crevice[:, None]
        color = color * (1 - 0.35 * dust[:, None]) + DUST_COLOR * 0.35 * dust[:, None]
        color = color * (1 - 0.85 * soot[:, None]) + SOOT_COLOR * 0.85 * soot[:, None]
        # техника (01.12.2026): грязь и пыль снизу - брызги из-под колёс и гусениц, гуще у земли
        mud = np.zeros(len(material))
        if self.ground_dirt > 0:
            above = self.sample_position[:, 1] - self.positions[:, 1].min()
            mud = smoothstep(self.ground_dirt, 0.0, above) * (0.45 + 0.55 * fbm(position * 0.7 + 13.0, 4))
            mud = np.clip(mud * 1.2, 0, 0.85) * ~glowing
            color = color * (1 - mud[:, None]) + MUD_COLOR * (0.9 + 0.2 * grain[:, None]) * mud[:, None]
        floor = np.where(bright, BRIGHT_AO_FLOOR, 0.42)
        color *= (floor + (1 - floor) * self.sample_ao)[:, None]
        # свечение - без износа и тени
        color = np.where(glowing[:, None], base, color)
        # 05.12.2026: канал ствола - не освещается (шейдер rgbGen identity), темнота вглубь по
        # затенению: у среза тёмно-серый, дальше чёрный. Раньше стенка канала была материалом
        # 'dark' с освещением и бликом - на свету внутренность ствола была видна серой
        bore = material == 'bore'
        if bore.any():
            fade = np.clip(self.sample_ao[bore] * 1.6, 0, 1) ** 2
            color[bore] = BORE_COLOR * (0.08 + 0.92 * fade)[:, None]

        # маска классов
        specular = np.array([SPECULAR.get(name, 0.0) for name in material])
        gloss = np.clip(1.0 - 0.5 * dust - 0.45 * crevice - 0.8 * soot - 0.8 * mud + 0.25 * edge_light, 0.05, 1.5)
        mask = np.zeros((len(material), 4))
        mask[:, 0] = BARE_METAL[0] * bare
        mask[:, 2] = np.maximum(np.clip(specular * gloss, 0, 1), BARE_METAL[2] * bare)
        mask[glowing] = (0.0, 0.0, 0.0, 1.0)
        mask[:, 0] = np.maximum(mask[:, 0], np.array([REFLECTION.get(name, 0.0) for name in material]) * gloss.clip(0, 1))
        mask[glowing] = (0.0, 0.0, 0.0, 1.0)
        mask[material == 'bore'] = 0.0      # канал: без отражения и блика
        self.color, self.mask = np.clip(color, 0, 255), mask
        # рельеф: скругление к выпуклым рёбрам, сколы, царапины
        roll = 1 - smoothstep(0.0, EDGE_ROLL_WIDTH, self.sample_convex)
        self.height = (-EDGE_ROLL * roll * roll - PAINT_THICKNESS * bare * painted - SCRATCH_DEPTH * scratch) * ~glowing
        # 03.12.2026: полированная бронза без рельефа - на гладкой фигуре скругление кромок давало шум,
        # а нормировка наклонов (write_bump) растягивала его до «чеканки»
        self.height[material == 'bronze'] = 0.0
        self.height[material == 'bore'] = 0.0

    def apply_decals(self, color, position, normal):
        """надписи и знаки (01.12.2026): asset.extras.walker_decals модели (make_robots.py,
        координаты glTF): kind 'text' (lines, color, background - подложка или нет) или
        'triangle' (красный треугольник-предупреждение); центр, нормаль, верх, ширина и высота
        прямоугольника. Проецируются на точки, у которых нормаль смотрит туда же и которые лежат
        у плоскости надписи."""
        decals = self.document.get('asset', {}).get('extras', {}).get('walker_decals', [])
        for decal in decals:
            center = np.array(decal['center'], dtype=float)
            facing = np.array(decal['normal'], dtype=float)
            facing /= np.linalg.norm(facing)
            up = np.array(decal['up'], dtype=float)
            up -= facing * (up @ facing)
            up /= np.linalg.norm(up)
            right = np.cross(up, facing)
            offset = position - center
            u_coord = offset @ right / decal['width'] + 0.5
            v_coord = 0.5 - offset @ up / decal['height']
            near = (np.abs(offset @ facing) < decal.get('depth', 0.3)) & (normal @ facing > 0.6) \
                & (u_coord >= 0) & (u_coord < 1) & (v_coord >= 0) & (v_coord < 1)
            if not near.any():
                continue
            image = decal_image(decal)
            height, width = image.shape[:2]
            cols = np.clip((u_coord[near] * width).astype(int), 0, width - 1)
            rows = np.clip((v_coord[near] * height).astype(int), 0, height - 1)
            texel = image[rows, cols]
            alpha = texel[:, 3:4] / 255.0
            color[near] = color[near] * (1 - alpha) + texel[:, :3] * alpha
        return color

    def to_image(self, values, channels):
        size = self.resolution * SUPERSAMPLE
        image = np.zeros((size, size, channels))
        image[self.sample_rows, self.sample_cols] = values.reshape(len(self.sample_rows), channels)
        covered = np.zeros((size, size), dtype=bool)
        covered[self.sample_rows, self.sample_cols] = True
        _, (near_rows, near_cols) = ndimage.distance_transform_edt(~covered, return_indices=True)
        return image[near_rows, near_cols]

    def write_images(self):
        color = Image.fromarray(np.round(self.to_image(self.color, 3)).astype(np.uint8), 'RGB')
        color.resize((self.resolution, self.resolution), Image.LANCZOS).save(os.path.join(FOLDER, f'{self.name}.jpg'), quality=90)
        mask = Image.fromarray(np.round(self.to_image(self.mask * 255, 4)).astype(np.uint8), 'RGBA')
        # 03.12.2026: каждый канал отдельно - resize в режиме RGBA домножает цвет на альфу (у маски
        # альфа - свечение, почти везде 0), и металл, блеск и стекло во всех масках были нулями
        half = (self.resolution // 2, self.resolution // 2)
        mask = Image.merge('RGBA', [band.resize(half, Image.LANCZOS) for band in mask.split()])
        mask.save(os.path.join(FOLDER, f'{self.name}_mask.tga'))

    def write_bump(self):
        """<id>_bump.tga: наклоны рельефа по осям атласа (r - вдоль u, g - вдоль v; 128 - ровно,
        128 +- 127 - +-предел); предел (единицы Quake на тексель) идёт в materialBump шейдера."""
        image = self.to_image(self.height, 1)[..., 0]
        size = self.resolution
        image = np.array(Image.fromarray(image.astype(np.float32), 'F').resize((size, size), Image.BILINEAR))
        slope_u = np.zeros_like(image); slope_v = np.zeros_like(image)
        slope_u[:, 1:-1] = (image[:, 2:] - image[:, :-2]) * 0.5
        slope_v[1:-1, :] = (image[2:, :] - image[:-2, :]) * 0.5
        if not np.any(slope_u) and not np.any(slope_v):
            # 02.12.2026: ровная поверхность (статуи без износа) - ни файла, ни materialBump:
            # семь однотонных карт 2048 x 2048 грузились при каждой загрузке карты
            self.bump_range = None
            print(f'  {self.name}: no relief, no bump map')
            return
        self.bump_range = max(float(np.percentile(np.abs(np.concatenate([slope_u.ravel(), slope_v.ravel()])), 99.5)), 0.002)
        red = 128 + 127 * np.clip(slope_u / self.bump_range, -1, 1)
        green = 128 + 127 * np.clip(slope_v / self.bump_range, -1, 1)
        pixels = np.stack([red, green, np.full_like(red, 128)], axis=-1)
        Image.fromarray(np.round(pixels).astype(np.uint8), 'RGB').save(os.path.join(FOLDER, f'{self.name}_bump.tga'))
        print(f'  {self.name}: bump range {self.bump_range:.4f} units per texel')

    def rewrite_glb(self):
        """новые вершины: пара (вершина атласа, исходная вершина); примитивы индексированные."""
        document, old_binary = self.document, self.binary
        mesh_accessors = set()
        for mesh in document['meshes']:
            for primitive in mesh['primitives']:
                mesh_accessors.update(primitive['attributes'].values())
                if 'indices' in primitive:
                    mesh_accessors.add(primitive['indices'])
        new_binary = bytearray()
        new_views, new_accessors, accessor_remap, view_remap = [], [], {}, {}

        def add_view(data, target=None):
            new_binary.extend(b'\0' * (-len(new_binary) % 4))
            view = {'buffer': 0, 'byteOffset': len(new_binary), 'byteLength': len(data)}
            if target:
                view['target'] = target
            new_binary.extend(data)
            new_views.append(view)
            return len(new_views) - 1

        for index, info in enumerate(document['accessors']):
            if index in mesh_accessors:
                continue
            view_index = info['bufferView']
            if view_index not in view_remap:
                view = document['bufferViews'][view_index]
                start = view.get('byteOffset', 0)
                view_remap[view_index] = add_view(old_binary[start:start + view['byteLength']])
                if 'byteStride' in view:
                    new_views[view_remap[view_index]]['byteStride'] = view['byteStride']
            copy = dict(info)
            copy['bufferView'] = view_remap[view_index]
            accessor_remap[index] = len(new_accessors)
            new_accessors.append(copy)

        def add_accessor(array, kind, target, component=5126):
            array = np.ascontiguousarray(array)
            info = {'bufferView': add_view(array.tobytes(), target), 'componentType': component, 'count': len(array), 'type': kind}
            if kind == 'VEC3' and component == 5126:
                info['min'] = array.min(axis=0).tolist()
                info['max'] = array.max(axis=0).tolist()
            new_accessors.append(info)
            return len(new_accessors) - 1

        for primitive_info in self.primitives:
            first, count = primitive_info['first_face'], primitive_info['faces']
            atlas_corners = self.atlas_faces[first:first + count].reshape(-1)
            original_corners = (self.faces[first:first + count] - primitive_info['first_vertex']).reshape(-1)
            unique, inverse = np.unique(np.stack([atlas_corners, original_corners], axis=1), axis=0, return_inverse=True)
            inverse = inverse.reshape(-1)
            indices = inverse.astype(np.uint16 if len(unique) < 65536 else np.uint32)
            primitive = document['meshes'][primitive_info['mesh']]['primitives'][primitive_info['primitive']]
            primitive['attributes'] = {
                'POSITION': add_accessor(primitive_info['local'][unique[:, 1]].astype(np.float32), 'VEC3', 34962),
                'NORMAL': add_accessor(primitive_info['normal'][unique[:, 1]].astype(np.float32), 'VEC3', 34962),
                'TEXCOORD_0': add_accessor(self.atlas_uv[unique[:, 0]].astype(np.float32), 'VEC2', 34962),
            }
            primitive['indices'] = add_accessor(indices, 'SCALAR', 34963, 5123 if indices.dtype == np.uint16 else 5125)
            primitive.pop('mode', None)

        for animation in document.get('animations', []):
            for sampler in animation['samplers']:
                sampler['input'] = accessor_remap[sampler['input']]
                sampler['output'] = accessor_remap[sampler['output']]
        document['accessors'] = new_accessors
        document['bufferViews'] = new_views
        document['buffers'] = [{'byteLength': len(new_binary)}]
        for material in document['materials']:
            material.setdefault('extras', {})['q3_shader'] = f'{WEAPON_DIR}/{self.name}_{material_class(material["name"])}'
        write_glb(self.path, document, new_binary)

    def shaders(self):
        """шейдеры классов этого орудия и шейдер одного прохода."""
        prefix = f'{WEAPON_DIR}/{self.name}'
        pass_name = f'{prefix}_pass'
        classes = sorted({material_class(name) for name in self.material_names})
        text = []
        for klass in classes:
            body = f'{KEYWORDS}\tmaterialPass {pass_name}\n'
            if klass == 'barrel':
                # не в общем проходе: атлас и три слоя от взгляда (как шток, слабее)
                body = (f'\t{{\n\t\tmap {prefix}.jpg\n\t\trgbGen lightingDiffuse\n\t}}\n'
                        f'\t{{\n\t\tmap $whiteimage\n\t\tblendFunc GL_ZERO GL_SRC_ALPHA\n'
                        f'\t\talphaGen viewFacing {BARREL_EDGE[0]:g} {BARREL_EDGE[1]:g}\n\t}}\n')
                for level, exponent in (BARREL_SHEEN, BARREL_GLINT):
                    body += (f'\t{{\n\t\tmap $whiteimage\n\t\tblendFunc GL_SRC_ALPHA GL_ONE\n'
                             f'\t\trgbGen const ( {level:g} {level:g} {level - 0.01:g} )\n'
                             f'\t\talphaGen viewFacing 0 {exponent:g}\n\t}}\n')
                body += (f'\t{{\n\t\tmap {ENV_SHINE}\n\t\ttcGen environment\n\t\tblendFunc GL_SRC_ALPHA GL_ONE\n'
                         f'\t\trgbGen const ( 0.30 0.30 0.30 )\n\t\talphaGen lightingSpecular\n\t}}\n')
            elif klass == 'bore':
                # канал ствола (05.12.2026): атлас как есть, без освещения, отражения и блика
                body = f'\t{{\n\t\tmap {prefix}.jpg\n\t\trgbGen identity\n\t}}\n'
            elif klass == 'glass':
                # прозрачное стекло (01.12.2026): умножение на холодный серо-зелёный тон и отражение
                # окружения поверх; видно, что внутри кабины
                text.append(f'{prefix}_glass\n{{\n\tcull none\n\tsurfaceparm trans\n'
                            f'\t{{\n\t\tmap $whiteimage\n\t\tblendFunc GL_DST_COLOR GL_ZERO\n'
                            f'\t\trgbGen const ( 0.56 0.64 0.66 )\n\t}}\n'
                            f'\t{{\n\t\tmap {ENV_SHINE}\n\t\ttcGen environment\n\t\tblendFunc GL_ONE GL_ONE\n'
                            f'\t\trgbGen const ( 0.20 0.21 0.23 )\n\t}}\n}}\n')
                continue
            elif klass == 'glow':
                body += (f'\t{{\n\t\tmap {prefix}.jpg\n\t\trgbGen wave sin {GLOW_WAVE[0]:g} {GLOW_WAVE[1]:g} '
                         f'{GLOW_WAVE[2]:g} {GLOW_WAVE[3]:g}\n\t}}\n')
            else:
                shine = 0.55 if klass == 'metal' else 0.35
                body += (f'\t{{\n\t\tmap {prefix}.jpg\n\t\trgbGen lightingDiffuse\n\t}}\n'
                         f'\t{{\n\t\tmap {ENV_SHINE}\n\t\ttcGen environment\n\t\tblendFunc GL_SRC_ALPHA GL_ONE\n'
                         f'\t\trgbGen const ( {shine:.2f} {shine:.2f} {shine:.2f} )\n\t\talphaGen lightingSpecular\n\t}}\n')
            text.append(f'{prefix}_{klass}\n{{\n{body}}}\n')
        bump = f'\tmaterialBump {prefix}_bump.tga {self.bump_range:.5f}\n' if self.bump_range else ''
        text.append(f'{pass_name}\n{{\n{KEYWORDS}\tmaterialImages {prefix}_mask.tga {ENV_SHINE} '
                    f'{GLOW_WAVE[0]:g} {GLOW_WAVE[1]:g} {GLOW_WAVE[2]:g} {GLOW_WAVE[3]:g}\n'
                    f'{bump}'
                    f'\t{{\n\t\tmap {prefix}.jpg\n\t\trgbGen lightingDiffuse\n\t}}\n}}\n')
        return text


# ================================================================ шейдеры

def remove_blocks(text, names):
    """убирает блоки шейдеров с этими именами (имя в начале строки, тело в фигурных скобках)."""
    for name in names:
        match = re.search(rf'(?m)^{re.escape(name)}\s*\n\{{', text)
        if not match:
            continue
        depth, cursor = 0, match.end() - 1
        while True:
            if text[cursor] == '{':
                depth += 1
            elif text[cursor] == '}':
                depth -= 1
                if depth == 0:
                    break
            cursor += 1
        end = cursor + 1
        while end < len(text) and text[end] in '\r\n':
            end += 1
        text = text[:match.start()] + text[end:]
    return text


def main():
    if not os.path.isdir(FOLDER):
        print('bake_weapons: no', FOLDER)
        return
    weapons = [Weapon(file) for file in sorted(os.listdir(FOLDER)) if file.endswith('.glb')]
    todo = [weapon for weapon in weapons if not weapon.baked()]
    if not todo:
        print('bake_weapons: already baked')
        return
    shader_text = []
    for weapon in todo:
        print('weapon', weapon.name)
        weapon.collect()
        weapon.unwrap()
        weapon.rasterize()
        weapon.ambient_occlusion()
        weapon.edges()
        weapon.compose()
        weapon.write_images()
        weapon.write_bump()
        weapon.rewrite_glb()
        shader_text += weapon.shaders()
    # старые шейдеры материалов и их текстуры (make_robots.py, make_material_pass.py) больше не нужны
    text = open(SHADER_FILE, encoding='ascii').read()
    old = [f'{WEAPON_DIR}/{material}' for material in MATERIAL_COLORS] + [f'{WEAPON_DIR}/weapons_pass']
    text = remove_blocks(text, old + [block.split('\n', 1)[0] for block in shader_text])
    text = text.rstrip('\n') + '\n\n' + '\n'.join(shader_text)
    open(SHADER_FILE, 'w', encoding='ascii', newline='\n').write(text)
    for name in list(MATERIAL_COLORS) + ['weapons', 'weapons_mask']:
        for extension in ('.jpg', '.tga'):
            path = os.path.join(FOLDER, name + extension)
            if os.path.exists(path):
                os.remove(path)
    print('bake_weapons:', ', '.join(f'{weapon.name} {weapon.resolution}' for weapon in todo))


main()
