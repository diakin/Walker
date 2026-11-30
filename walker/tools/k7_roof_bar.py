"""Убрать светлую планку на крыше кабины K7 (WALKER, 30.11.2026).

python3 walker/tools/k7_roof_bar.py <head.glb> [out.glb]

В исходной модели поверх кабины вдоль оси лежал брус из metal_gray 0.13 x 0.2 x 0.85
(узел без имени, центр (0, 0.497, 0.233), наклонён вперёд на 15.5 градуса). Назначения у него
нет, по просьбе он убран вместе с жёлтой накладкой у заднего конца (trim_yellow 0.16 x 0.06 x 0.2,
центр (0, 0.56, 0.07), тот же наклон). Узлы ищутся по материалу, месту и размеру; повторный
запуск ничего не находит. Узел остаётся пустым, чтобы номера узлов в анимациях не менялись.
"""
import sys
import k7_hydraulics as glb


def main():
    source = sys.argv[1]
    target = sys.argv[2] if len(sys.argv) > 2 else source
    document, binary = glb.read_glb(source)
    materials = [material['name'] for material in document['materials']]
    found = []
    for index, node in enumerate(document['nodes']):
        if 'mesh' not in node:
            continue
        primitives = document['meshes'][node['mesh']]['primitives']
        names = [materials[primitive['material']] for primitive in primitives]
        accessor = document['accessors'][primitives[0]['attributes']['POSITION']]
        extent = sorted(high - low for low, high in zip(accessor['min'], accessor['max']))
        translation = node.get('translation', [0, 0, 0])
        if abs(translation[0]) > 0.05 or not 0.4 < translation[1] < 0.6:
            continue
        bar = names == ['metal_gray'] and 0.75 < extent[2] < 0.95 and extent[1] < 0.25
        pad = names == ['trim_yellow'] and extent[2] < 0.25 and extent[0] < 0.08 and 0.0 < translation[2] < 0.15
        if bar or pad:
            found.append(index)
    if not found:
        raise SystemExit('no roof bar (already removed?)')
    for index in found:
        node = document['nodes'][index]
        node.pop('mesh')
        node['name'] = 'removed_roof_bar'
    used = sorted({node['mesh'] for node in document['nodes'] if 'mesh' in node})
    remap = {old: new for new, old in enumerate(used)}
    document['meshes'] = [document['meshes'][index] for index in used]
    for node in document['nodes']:
        if 'mesh' in node:
            node['mesh'] = remap[node['mesh']]
    glb.write_glb(target, document, binary)
    print(f'{target}: roof bar nodes removed: {found}')


if __name__ == '__main__':
    main()
