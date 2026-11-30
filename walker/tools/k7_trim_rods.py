"""Убрать с K7 тонкие жёлтые и оранжевые планки и мелкие непонятные выступы (WALKER, 30.11.2026).

python3 walker/tools/k7_trim_rods.py <папка модели K7>

В исходной модели по кабине, бортам корпуса, бёдрам и голеням шли прутки сечением 0,02-0,03
(trim_yellow, orange): на кабине они протыкали шар и торчали из него обрубками, на бортах
висели вдоль рёбер. Там же два жёлтых кубика 0,1 x 0,07 x 0,06 на правом коробе и оранжевые
бобышки 0,1 x 0,12 x 0,12 на стопах. Назначения у них нет, по просьбе убраны.

Узлы ищутся по части, материалу, месту (допуск 0,02) и размеру (допуск 0,01); у узла
снимается сетка, сам узел остаётся (номера узлов в анимациях не меняются). Повторный запуск
ничего не находит и ничего не меняет.
"""
import os
import sys
import k7_hydraulics as glb

# (часть, материал, центр узла, размеры сетки, что это)
TARGETS = [
    ('head', 'trim_yellow', (-0.5, 0.2, 0.3), (0.03, 0.03, 0.7), 'пруток через кабину слева'),
    ('head', 'trim_yellow', (0.5, 0.2, 0.3), (0.03, 0.03, 0.7), 'пруток через кабину справа'),
    ('head', 'orange', (-0.52, -0.25, 0.3), (0.03, 0.03, 0.5), 'нижний пруток кабины слева'),
    ('head', 'orange', (0.52, -0.25, 0.3), (0.03, 0.03, 0.5), 'нижний пруток кабины справа'),
    ('upper', 'trim_yellow', (-1.165, 0.22, -0.62), (0.03, 0.03, 0.95), 'пруток по левому борту'),
    ('upper', 'orange', (-1.17, -0.24, -0.35), (0.03, 0.03, 0.4), 'нижний пруток по левому борту'),
    ('upper', 'trim_yellow', (1.135, 0.3, -0.32), (0.03, 0.03, 0.9), 'пруток по правому борту'),
    ('upper', 'orange', (1.14, -0.3, -0.25), (0.03, 0.03, 0.6), 'нижний пруток по правому борту'),
    ('upper', 'trim_yellow', (0.82, 0.3, 0.25), (0.1, 0.07, 0.06), 'жёлтый кубик на правом коробе'),
    ('upper', 'trim_yellow', (0.98, 0.3, 0.25), (0.1, 0.07, 0.06), 'жёлтый кубик на правом коробе'),
    ('lower', 'orange', (0.23, -0.45, 0.17), (0.02, 0.5, 0.03), 'пруток на бедре'),
    ('lower', 'orange', (-0.23, -0.45, 0.17), (0.02, 0.5, 0.03), 'пруток на бедре'),
    ('lower', 'trim_yellow', (0.18, -0.38, 0.2), (0.03, 0.4, 0.02), 'пруток на голени'),
    ('lower', 'trim_yellow', (-0.18, -0.38, 0.2), (0.03, 0.4, 0.02), 'пруток на голени'),
    ('lower', 'orange', (0.0, -0.08, -0.17), (0.1, 0.12, 0.12), 'бобышка на стопе'),
]


def matches(document, node, materials, material, centre, size):
    if 'mesh' not in node:
        return False
    primitives = document['meshes'][node['mesh']]['primitives']
    if [materials[primitive['material']] for primitive in primitives] != [material]:
        return False
    translation = node.get('translation', [0, 0, 0])
    if any(abs(have - want) > 0.02 for have, want in zip(translation, centre)):
        return False
    accessor = document['accessors'][primitives[0]['attributes']['POSITION']]
    extent = [high - low for low, high in zip(accessor['min'], accessor['max'])]
    return all(abs(have - want) <= 0.01 for have, want in zip(extent, size))


def main():
    folder = sys.argv[1]
    total = 0
    for part in ('head', 'upper', 'lower'):
        path = os.path.join(folder, part + '.glb')
        document, binary = glb.read_glb(path)
        materials = [material['name'] for material in document['materials']]
        removed = []
        for target_part, material, centre, size, label in TARGETS:
            if target_part != part:
                continue
            for index, node in enumerate(document['nodes']):
                if matches(document, node, materials, material, centre, size):
                    node.pop('mesh')
                    node['name'] = 'removed_trim'
                    removed.append((index, label))
        if not removed:
            continue
        used = sorted({node['mesh'] for node in document['nodes'] if 'mesh' in node})
        remap = {old: new for new, old in enumerate(used)}
        document['meshes'] = [document['meshes'][index] for index in used]
        for node in document['nodes']:
            if 'mesh' in node:
                node['mesh'] = remap[node['mesh']]
        glb.write_glb(path, document, binary)
        total += len(removed)
        for index, label in removed:
            print(f'{part}: node {index} removed ({label})')
    print(f'removed {total} nodes')


if __name__ == '__main__':
    main()
