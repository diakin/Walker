#!/usr/bin/env python3
"""Бедро K7 продлено вверх (WALKER, 29.11.2026).

python3 walker/tools/k7_thigh_top.py [путь к lower.glb]

Ось вращения бедра (узел hip_L/hip_R) стояла у самого верхнего края бедра: верх бронеплиты
бедра (узел thigh, сетка y +-0.5 вокруг -0.47) был на 0.03 выше оси, и в ангаре казалось,
что бедро висит на краю. Верхний конец плиты поднимается на RAISE: вершины выше
TOP_ZONE (в координатах сетки) сдвигаются вверх, скругления верхних рёбер сохраняются,
вытягивается прямой участок. Новый верх 0.22 над осью - под площадкой поручня (0.235).

Повторный запуск ничего не меняет (сетка уже выше 0.55).
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import k7_hydraulics as glb      # noqa: E402

DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'assets', 'baseq3',
                       'models', 'players', 'walker', 'lower.glb')
RAISE = 0.19
TOP_ZONE = 0.3


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
    document, binary = glb.read_glb(path)
    binary = bytearray(binary)
    accessors = set()
    for node in document['nodes']:
        if node.get('name') == 'thigh' and 'mesh' in node:
            for primitive in document['meshes'][node['mesh']]['primitives']:
                accessors.add(primitive['attributes']['POSITION'])
    changed = 0
    for index in sorted(accessors):
        info = document['accessors'][index]
        if info['max'][1] > 0.55:
            print(f'{path}: thigh already raised')
            return
        view = document['bufferViews'][info['bufferView']]
        offset = view.get('byteOffset', 0) + info.get('byteOffset', 0)
        positions = np.frombuffer(binary, dtype=np.float32, count=info['count'] * 3, offset=offset).reshape(-1, 3).copy()
        top = positions[:, 1] > TOP_ZONE
        positions[top, 1] += RAISE
        binary[offset:offset + positions.nbytes] = positions.tobytes()
        info['max'][1] = float(positions[:, 1].max())
        changed += int(top.sum())
    glb.write_glb(path, document, bytes(binary))
    print(f'{path}: thigh top raised by {RAISE} ({changed} vertices)')


if __name__ == '__main__':
    main()
