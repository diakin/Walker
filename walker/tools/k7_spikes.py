"""Убрать с K7 шипы на носках, пятках и коленях (WALKER, 30.11.2026).

python3 walker/tools/k7_spikes.py <папка модели K7>

В исходной модели на каждой стопе по два шипа спереди (metal_gray, конус 0,2 x 0,24 x 0,2
в (±0,14, -0,32, 0,84)) и один сзади (0,16 x 0,2 x 0,16 в (0, -0,32, -0,6)), на каждом колене
шип из камуфляжа (camo_green, конус 0,2 x 0,32 x 0,2 в (0, 0,12, 0,33)). По просьбе убраны.
Поиск, как в k7_trim_rods.py: часть, материал, место (допуск 0,02), размер (допуск 0,01); у
узла снимается сетка, сам узел остаётся. Повторный запуск ничего не меняет.
"""
import os
import sys
import k7_hydraulics as glb
from k7_trim_rods import matches

TARGETS = [
    ('lower', 'metal_gray', (-0.14, -0.32, 0.84), (0.2, 0.24, 0.2), 'шип на носке'),
    ('lower', 'metal_gray', (0.14, -0.32, 0.84), (0.2, 0.24, 0.2), 'шип на носке'),
    ('lower', 'metal_gray', (0.0, -0.32, -0.6), (0.16, 0.2, 0.16), 'шип на пятке'),
    ('lower', 'camo_green', (0.0, 0.12, 0.33), (0.2, 0.32, 0.2), 'шип на колене'),
]


def main():
    folder = sys.argv[1]
    path = os.path.join(folder, 'lower.glb')
    document, binary = glb.read_glb(path)
    materials = [material['name'] for material in document['materials']]
    removed = []
    for part, material, centre, size, label in TARGETS:
        for index, node in enumerate(document['nodes']):
            if matches(document, node, materials, material, centre, size):
                node.pop('mesh')
                node['name'] = 'removed_spike'
                removed.append((index, label))
    if removed:
        used = sorted({node['mesh'] for node in document['nodes'] if 'mesh' in node})
        remap = {old: new for new, old in enumerate(used)}
        document['meshes'] = [document['meshes'][index] for index in used]
        for node in document['nodes']:
            if 'mesh' in node:
                node['mesh'] = remap[node['mesh']]
        glb.write_glb(path, document, binary)
    for index, label in removed:
        print(f'lower: node {index} removed ({label})')
    print(f'removed {len(removed)} nodes')


if __name__ == '__main__':
    main()
