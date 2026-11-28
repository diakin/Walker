"""Отрезать задний зелёный ящик корпуса K7 (WALKER, 29.11.2026).

python3 walker/tools/k7_rear_box.py <upper.glb> [out.glb]

В исходной модели к задней грани корпуса (hull, z от -0.85 до 0.85) приставлен ящик
"engine" (камуфляж camo_green, 1.48 x 0.88 x 0.78, центр z = -1.15). С ним уходят его детали:
тёмная плита под ним (metal_dark, z = -1.15), оранжевые полосы на его боках (x = ±0.74,
z = -1.15) и жёлтая полоса на стыке с корпусом (trim_yellow, y = 0.49, z = -0.86). Корпус
кончается своей задней гранью. Узлы остаются пустыми (номера узлов в анимациях прежние),
сетки удаляются. Повторный запуск ничего не находит.
"""
import sys
import k7_hydraulics as glb

BOX_Z = -1.15
SEAM = (0.49, -0.86)        # жёлтая полоса на стыке: y, z


def is_rear_part(node, materials, document):
    if 'mesh' not in node:
        return False
    if node.get('name') == 'engine':
        return True
    position = node.get('translation', [0, 0, 0])
    kinds = {materials[primitive['material']] for primitive in document['meshes'][node['mesh']]['primitives']}
    if abs(position[2] - BOX_Z) < 0.01 and abs(position[1]) < 0.45 and kinds <= {'metal_dark', 'orange'}:
        return True
    return kinds == {'trim_yellow'} and abs(position[1] - SEAM[0]) < 0.01 and abs(position[2] - SEAM[1]) < 0.01


def main():
    source = sys.argv[1]
    target = sys.argv[2] if len(sys.argv) > 2 else source
    document, binary = glb.read_glb(source)
    materials = [material['name'] for material in document['materials']]
    found = [index for index, node in enumerate(document['nodes']) if is_rear_part(node, materials, document)]
    if not any(document['nodes'][index].get('name') == 'engine' for index in found):
        raise SystemExit('no rear box "engine" (already removed?)')
    for index in found:
        node = document['nodes'][index]
        node.pop('mesh')
        node['name'] = 'removed_rear_box'
    used = sorted({node['mesh'] for node in document['nodes'] if 'mesh' in node})
    remap = {old: new for new, old in enumerate(used)}
    document['meshes'] = [document['meshes'][index] for index in used]
    for node in document['nodes']:
        if 'mesh' in node:
            node['mesh'] = remap[node['mesh']]
    glb.write_glb(target, document, binary)
    print(f'{target}: rear box nodes removed: {found}')


if __name__ == '__main__':
    main()
