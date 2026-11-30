"""Светильники K7 по образцам и антенна на месте (WALKER, 30.11.2026).

python3 walker/tools/k7_lamps.py <папка модели K7 (assets/baseq3/models/players/walker)>

Правит upper.glb и lower.glb, пишет текстуры стёкол и строки в .skin. Повторный запуск
ничего не делает (светильники ищутся по материалу light_cyan, антенна - по зазору).

1. Антенна на крыше (upper). Штырь (metal_gray, длина 0.75) и его основание (metal_dark,
   0.06 x 0.12 x 0.07) наклонены одинаково, но низ штыря выходил из основания вбок на 0.03,
   а основание висело над корпусом на 0.02 - штырь не был соединён с корпусом. Основание
   опускается на корпус (с заходом 0.005), штырь ставится так, что его низ входит в середину
   верха основания на ANTENNA_EMBED по своей оси.
2. Плашка на крыше (upper, light_cyan 0.42 x 0.06 x 0.13 на тёмной плите) -> прожектор по
   образцу: фланец и тумба на плите, корпус (panel_light) со скруглённой спинкой, тёмная рамка,
   стекло с матрицей светодиодов (материал lamp_led, 2 x 6 отражателей), смотрит вперёд.
3. Голубые коробочки на поручнях бёдер (lower, light_cyan 0.07 x 0.09 x 0.17) -> круглые фары:
   корпус (metal_dark) со спинкой, светлый обод (metal_gray), рифлёное стекло (lamp_lens),
   смотрят вперёд; середина там же, где была коробочка (на трубе поручня).

Узлы остаются на своих местах (номера узлов в анимациях прежние), меняются их сетки.
Новые материалы светятся (bake_walker.py: GLOWING), их рисунок - lamp_textures.py.
"""
import math
import os
import sys
import numpy as np
import k7_hydraulics as glb
import lamp_textures

ANTENNA_EMBED = 0.03        # низ штыря в основании, по оси штыря
BASE_SINK = 0.005           # основание заходит в корпус
SIDES = 24


# ---------------------------------------------------------------- геометрия

def cylinder_between(part, start, end, radius, caps=(True, True), sides=SIDES):
    """цилиндр от start до end (любая ось); крышки - плоские."""
    start, end = np.array(start, float), np.array(end, float)
    axis = end - start
    axis /= np.linalg.norm(axis)
    helper = np.array([0, 1.0, 0]) if abs(axis[1]) < 0.9 else np.array([1.0, 0, 0])
    side_u = np.cross(axis, helper); side_u /= np.linalg.norm(side_u)
    side_v = np.cross(axis, side_u)
    positions, normals, uvs, faces = [], [], [], []
    for step in range(sides + 1):
        angle = 2 * math.pi * step / sides
        direction = side_u * math.cos(angle) + side_v * math.sin(angle)
        for point, v_value in ((start, 0.0), (end, 1.0)):
            positions.append(point + direction * radius); normals.append(direction); uvs.append((step / sides, v_value))
    for step in range(sides):
        first = step * 2
        faces += [(first, first + 2, first + 1), (first + 1, first + 2, first + 3)]
    part.add(positions, normals, uvs, faces)
    for point, sign, wanted in ((start, -1.0, caps[0]), (end, 1.0, caps[1])):
        if wanted:
            disc(part, point, axis * sign, radius, sides)


def disc(part, centre, normal, radius, sides=SIDES, up=None):
    """круг: uv во весь квадрат 0..1 (стекло фары); up - направление верха картинки."""
    centre, normal = np.array(centre, float), np.array(normal, float)
    normal /= np.linalg.norm(normal)
    up = np.array(up if up is not None else ([0, 1.0, 0] if abs(normal[1]) < 0.9 else [0, 0, 1.0]), float)
    right = np.cross(up, normal); right /= np.linalg.norm(right)
    up = np.cross(normal, right)
    positions, normals, uvs, faces = [centre], [normal], [(0.5, 0.5)], []
    for step in range(sides):
        angle = 2 * math.pi * step / sides
        positions.append(centre + (right * math.cos(angle) + up * math.sin(angle)) * radius)
        normals.append(normal)
        uvs.append((0.5 + 0.5 * math.cos(angle), 0.5 - 0.5 * math.sin(angle)))
    for step in range(sides):
        faces.append((0, 1 + step, 1 + (step + 1) % sides))
    part.add(positions, normals, uvs, faces)


def quad(part, corners, normal, uvs):
    part.add([np.array(corner, float) for corner in corners], [normal] * 4, uvs, [(0, 1, 2), (0, 2, 3)])


def searchlight(plate_top):
    """прожектор на крыше, в координатах узла бывшей плашки: смотрит вперёд (+z)."""
    parts = {name: glb.Part() for name in ('metal_dark', 'panel_light', 'lamp_led')}
    dark, body, lens = parts['metal_dark'], parts['panel_light'], parts['lamp_led']
    cylinder_between(dark, (0, plate_top - 0.004, 0), (0, plate_top + 0.012, 0), 0.07)       # фланец на плите
    cylinder_between(dark, (0, plate_top + 0.012, 0), (0, plate_top + 0.06, 0), 0.034)       # тумба
    low, high = plate_top + 0.06, plate_top + 0.19
    middle = (low + high) / 2
    glb.box(body, (-0.15, low, -0.06), (0.15, high, 0.05))                                   # корпус
    cylinder_between(body, (-0.15, middle, -0.06), (0.15, middle, -0.06), 0.065)              # скруглённая спинка
    glb.box(dark, (-0.15, high - 0.014, 0.05), (0.15, high, 0.066))                          # рамка стекла
    glb.box(dark, (-0.15, low, 0.05), (0.15, low + 0.014, 0.066))
    glb.box(dark, (-0.15, low + 0.014, 0.05), (-0.136, high - 0.014, 0.066))
    glb.box(dark, (0.136, low + 0.014, 0.05), (0.15, high - 0.014, 0.066))
    for side in (-1, 1):                                                                     # винты рамки
        cylinder_between(dark, (side * 0.143, high - 0.007, 0.066), (side * 0.143, high - 0.007, 0.072), 0.005, sides=8)
        cylinder_between(dark, (side * 0.143, low + 0.007, 0.066), (side * 0.143, low + 0.007, 0.072), 0.005, sides=8)
    top, bottom = high - 0.014, low + 0.014
    quad(lens, [(-0.136, bottom, 0.058), (0.136, bottom, 0.058), (0.136, top, 0.058), (-0.136, top, 0.058)],
         (0, 0, 1.0), [(0, 1), (1, 1), (1, 0), (0, 0)])
    return parts


def round_lamp():
    """круглая фара на поручне: середина в начале координат узла, смотрит вперёд (+z)."""
    parts = {name: glb.Part() for name in ('metal_dark', 'metal_gray', 'lamp_lens')}
    cylinder_between(parts['metal_dark'], (0, 0, -0.07), (0, 0, 0.035), 0.045, caps=(True, False))   # корпус
    cylinder_between(parts['metal_gray'], (0, 0, 0.035), (0, 0, 0.05), 0.05, caps=(True, False))      # обод
    # обод спереди - кольцо от края стекла до края обода
    ring = parts['metal_gray']
    positions, normals, uvs, faces = [], [], [], []
    for step in range(SIDES + 1):
        angle = 2 * math.pi * step / SIDES
        direction = np.array([math.cos(angle), math.sin(angle), 0])
        positions += [direction * 0.05 + [0, 0, 0.05], direction * 0.039 + [0, 0, 0.05]]
        normals += [(0, 0, 1.0), (0, 0, 1.0)]
        uvs += [(step / SIDES, 0), (step / SIDES, 1)]
    for step in range(SIDES):
        first = step * 2
        faces += [(first, first + 2, first + 1), (first + 1, first + 2, first + 3)]
    ring.add(positions, normals, uvs, faces)
    disc(parts['lamp_lens'], (0, 0, 0.046), (0, 0, 1.0), 0.04, up=(0, 1.0, 0))               # стекло чуть утоплено
    return parts


# ---------------------------------------------------------------- glb

def material_indices(document):
    """индексы материалов; lamp_led и lamp_lens добавляются (светятся, как light_cyan)."""
    names = [material['name'] for material in document['materials']]
    for name in ('lamp_led', 'lamp_lens'):
        if name in names:
            continue
        document['images'].append({'uri': f'{name}.jpg', 'mimeType': 'image/jpeg'})
        document['textures'].append({'source': len(document['images']) - 1})
        document['materials'].append({
            'name': name,
            'pbrMetallicRoughness': {'baseColorFactor': [1, 1, 1, 1], 'metallicFactor': 0, 'roughnessFactor': 0.2,
                                     'baseColorTexture': {'index': len(document['textures']) - 1}},
            'emissiveFactor': [1, 1, 1]})
        names.append(name)
    return {name: index for index, name in enumerate(names)}


def mesh_from_parts(document, binary, parts, materials, name):
    primitives = []
    for material, part in parts.items():
        if not part.positions:
            continue
        primitives.append({
            'attributes': {
                'POSITION': glb.add_accessor(document, binary, np.array(part.positions, np.float32), 'VEC3', 34962),
                'NORMAL': glb.add_accessor(document, binary, np.array(part.normals, np.float32), 'VEC3', 34962),
                'TEXCOORD_0': glb.add_accessor(document, binary, np.array(part.uvs, np.float32), 'VEC2', 34962)},
            'indices': glb.add_accessor(document, binary, np.array(part.indices, np.uint16), 'SCALAR', 34963),
            'material': materials[material]})
    document['meshes'].append({'name': name, 'primitives': primitives})
    return len(document['meshes']) - 1


def quat_matrix(quat):
    x, y, z, w = quat
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def node_materials(document, node):
    names = [material['name'] for material in document['materials']]
    return {names[primitive['material']] for primitive in document['meshes'][node['mesh']]['primitives']}


def mesh_extent(document, binary, node):
    points = np.concatenate([glb.accessor(document, binary, primitive['attributes']['POSITION'])
                             for primitive in document['meshes'][node['mesh']]['primitives']])
    return points.min(axis=0), points.max(axis=0)


def fix_antenna(document, binary):
    rod = base = None
    for node in document['nodes']:
        if 'mesh' not in node or 'rotation' not in node:
            continue
        low, high = mesh_extent(document, binary, node)
        kinds = node_materials(document, node)
        if kinds == {'metal_gray'} and abs((high[1] - low[1]) - 0.75) < 0.01:
            rod = node
        elif kinds == {'metal_dark'} and abs((high[1] - low[1]) - 0.12) < 0.01 and node['translation'][1] > 0.5:
            base = node
    if rod is None or base is None:
        raise SystemExit('antenna not found')
    if rod.get('extras', {}).get('walker_fixed'):
        return False
    rotation = quat_matrix(base['rotation'])
    base_low, base_high = mesh_extent(document, binary, base)
    # основание вниз до корпуса: самый низкий угол основания - на верх корпуса (0.475) минус заход
    corners = np.array([[x, y, z] for x in (base_low[0], base_high[0]) for y in (base_low[1], base_high[1])
                        for z in (base_low[2], base_high[2])]) @ rotation.T + base['translation']
    hull_top = 0.475
    base['translation'][1] = float(base['translation'][1] + hull_top - BASE_SINK - corners[:, 1].min())
    # середина верха основания и ось штыря
    top_centre = np.array(base['translation']) + rotation @ np.array([0, base_high[1], 0])
    rod_rotation = quat_matrix(rod['rotation'])
    axis = rod_rotation @ np.array([0, 1.0, 0])
    rod_low, rod_high = mesh_extent(document, binary, rod)
    half = (rod_high[1] - rod_low[1]) / 2
    centre = top_centre - axis * ANTENNA_EMBED + axis * half
    print(f'  antenna: base y {base["translation"][1]:.3f}, rod centre {rod["translation"]} -> {np.round(centre, 3).tolist()}')
    rod['translation'] = [float(value) for value in centre]
    rod.setdefault('extras', {})['walker_fixed'] = True
    return True


def drop_unused_meshes(document):
    """сетки без узлов убрать: их читают запекание и проход материалов, а запекание переписывает
    только используемые (как в k7_side_lamp.py)."""
    used = sorted({node['mesh'] for node in document['nodes'] if 'mesh' in node})
    remap = {old: new for new, old in enumerate(used)}
    document['meshes'] = [document['meshes'][index] for index in used]
    for node in document['nodes']:
        if 'mesh' in node:
            node['mesh'] = remap[node['mesh']]


def replace_upper(path):
    document, binary = glb.read_glb(path)
    changed = fix_antenna(document, binary)
    materials = material_indices(document)
    for node in document['nodes']:
        if 'mesh' in node and node_materials(document, node) == {'light_cyan'} and abs(node.get('translation', [0, 0, 0])[1] - 0.66) < 0.01:
            low, high = mesh_extent(document, binary, node)
            # верх тёмной плиты под плашкой: середина плиты на уровне низа плашки (0.63), плита 0.05 толщиной
            plate_top = low[1] + 0.025
            node['mesh'] = mesh_from_parts(document, binary, searchlight(plate_top), materials, 'searchlight')
            node['name'] = 'searchlight'
            changed = True
            print('  roof lamp -> searchlight')
    if changed:
        drop_unused_meshes(document)
        glb.write_glb(path, document, binary)
    return changed


def replace_lower(path):
    document, binary = glb.read_glb(path)
    materials = material_indices(document)
    found = 0
    for node in document['nodes']:
        if 'mesh' in node and node_materials(document, node) == {'light_cyan'}:
            node['mesh'] = mesh_from_parts(document, binary, round_lamp(), materials, 'handrail_lamp')
            node['name'] = 'handrail_lamp'
            found += 1
    if found:
        drop_unused_meshes(document)
        glb.write_glb(path, document, binary)
        print(f'  handrail lamps -> round lamps: {found}')
    return found > 0


def add_skin_lines(folder):
    for name in os.listdir(folder):
        if not name.endswith('.skin'):
            continue
        path = os.path.join(folder, name)
        text = open(path, encoding='ascii').read()
        for material in ('lamp_led', 'lamp_lens'):
            if f'{material},' not in text:
                text = text.rstrip('\n') + f'\n{material},models/players/walker/{material}\n'
        open(path, 'w', encoding='ascii', newline='\n').write(text)


def main():
    folder = sys.argv[1]
    lamp_textures.lamp_led().save(os.path.join(folder, 'lamp_led.jpg'), quality=92)
    lamp_textures.lamp_lens().save(os.path.join(folder, 'lamp_lens.jpg'), quality=92)
    upper = replace_upper(os.path.join(folder, 'upper.glb'))
    lower = replace_lower(os.path.join(folder, 'lower.glb'))
    if upper or lower:
        add_skin_lines(folder)
    print('k7_lamps:', 'upper changed' if upper else 'upper as is', '/', 'lower changed' if lower else 'lower as is')


if __name__ == '__main__':
    main()
