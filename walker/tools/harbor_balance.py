"""Проверка баланса карты «Harbor» и план сверху.

python3 harbor_balance.py [plan.png]

По расстановке harbor_layout.py строит сетку проходимости (шаг 10 единиц; постройки, ограды,
штабели, камни, глыбы, стволы деревьев, сваи вышек, скалы и море - непроходимы; препятствия
расширены на ROBOT_RADIUS) и считает кратчайшие пути (skimage MCP_Geometric) с учётом
телепортов: вход во врата переносит к их выходу у парных врат.
  - от зоны появления каждой команды до своих маяков, центра и маяков противника;
  - от своих маяков до центра и до ближайших врат;
  - долю пути до центра, видимую с маяка C (стены, дома, камни, кроны - заслон).
Пары для сравнения (отражение север-юг): синие A (запад) / B (восток, у моря) - красные D / E.
"""
import math, sys
import numpy as np
from PIL import Image, ImageDraw
from skimage.graph import MCP_Geometric
from scipy import ndimage

import harbor_layout as lay

STEP = 10
SIZE = int(2 * lay.PLAY / STEP)
COORDS = (np.arange(SIZE) + 0.5) * STEP - lay.PLAY      # x по столбцам, y по строкам (сверху вниз)


def to_cell(x, y):
    return (min(SIZE - 1, max(0, int((lay.PLAY - y) / STEP))), min(SIZE - 1, max(0, int((x + lay.PLAY) / STEP))))


def polygon_mask(points):
    image = Image.new('L', (SIZE, SIZE), 0)
    ImageDraw.Draw(image).polygon([((x + lay.PLAY) / STEP, (lay.PLAY - y) / STEP) for x, y in points], fill=1)
    return np.array(image, dtype=bool)


def obstacle_masks():
    """(непроходимое, непрозрачное для взгляда, море)"""
    solid = np.zeros((SIZE, SIZE), bool)
    opaque = np.zeros((SIZE, SIZE), bool)
    for kind, data in lay.ELEMENTS:
        if kind == 'stilts':
            for x, y in lay.stilt_posts(data):
                solid |= polygon_mask(lay.circle(x, y, 8, 8))
            continue
        mask = polygon_mask(lay.footprint(kind, data))
        solid |= mask
        if data.get('height', 999) >= 70:
            opaque |= mask
    for x, y, kind, height in lay.TREES:
        solid |= polygon_mask(lay.circle(x, y, height * lay.TRUNK_SHARE[kind], 12))
        if lay.CROWN_SHARE[kind]:
            opaque |= polygon_mask(lay.circle(x, y, height * lay.CROWN_SHARE[kind] * 0.6, 12))
    world_y = lay.PLAY - (np.arange(SIZE) + 0.5) * STEP
    shore = np.array([lay.shore_x(y) for y in world_y])
    # в море робот идёт по дну, но под воду с головой уходит за 180 от кромки: для путей
    # непроходимо всё море (мелководье у кромки - шириной в коробку робота - не в счёт)
    sea = COORDS[None, :] > shore[:, None]
    # гавань: парапет набережной
    return solid, opaque, sea


def gate_cells(blocked):
    """вход и выход каждых врат: клетки (вход - середина триггера, он проходим)."""
    result = []
    for data in lay.GATES:
        entry = lay.gate_entry(data)
        if entry is None:           # круг камней - только выход
            continue
        exit_point, _ = lay.gate_exit(lay.gate(data['target']))
        result.append((data['name'], to_cell(*entry), to_cell(*exit_point)))
    return result


def main():
    solid, opaque, sea = obstacle_masks()
    blocked = ndimage.binary_dilation(solid | sea, iterations=int(math.ceil(lay.ROBOT_RADIUS / STEP)))
    edge = int(math.ceil(lay.ROBOT_RADIUS / STEP))
    blocked[:edge, :] = blocked[-edge:, :] = blocked[:, :edge] = blocked[:, -edge:] = True
    # проходы к вратам: от выхода (на поле) до входа - коридор (пещеры уходят в скалу за PLAY)
    gates = gate_cells(blocked)
    for name, entry, exit_cell in gates:
        data = lay.gate(name)
        point, _ = lay.gate_exit(data)
        own_exit = to_cell(*point)
        rows = np.linspace(entry[0], own_exit[0], 40).round().astype(int)
        cols = np.linspace(entry[1], own_exit[1], 40).round().astype(int)
        for r, c in zip(rows, cols):
            blocked[max(0, r - 2):r + 3, max(0, c - 2):c + 3] = False
    costs = np.where(blocked, np.inf, 1.0)
    beacons = {letter: (x, y) for letter, x, y in lay.BEACONS}

    def raw_field(starts):
        mcp = MCP_Geometric(costs)
        cumulative, _ = mcp.find_costs(starts)
        return cumulative * STEP

    exit_fields = {name: raw_field([exit_cell]) for name, _, exit_cell in gates}

    def field_from(points):
        field = raw_field([to_cell(x, y) for x, y in points])
        for _ in range(2):              # вход во врата -> выход у парных
            for name, entry, _ in gates:
                if np.isfinite(field[entry]):
                    field = np.minimum(field, field[entry] + exit_fields[name])
        return field

    report = []
    routes = []
    c_cell = to_cell(*beacons['c'])
    for team, sign, own, enemy in (('blue', 1, 'ab', 'de'), ('red', -1, 'de', 'ab')):
        spawns = [(x, lay.SPAWN_Y * sign) for x in lay.SPAWN_XS]
        field = field_from(spawns)
        plain = raw_field([to_cell(x, y) for x, y in spawns])
        row = {'team': team}
        for label, letter in (('own_west', own[0]), ('own_east', own[1]), ('center', 'c'),
                              ('enemy_west', enemy[0]), ('enemy_east', enemy[1])):
            row[label] = field[to_cell(*beacons[letter])]
            row[label + '_walk'] = plain[to_cell(*beacons[letter])]
        for label, letter in (('west_to_c', own[0]), ('east_to_c', own[1])):
            row[label] = field_from([beacons[letter]])[c_cell]
        # до врат: ближайшая пещера своей стороны и западные врата
        cave = 'cave_blue' if sign > 0 else 'cave_red'
        row['to_cave'] = field[gates[[g[0] for g in gates].index(cave)][1]]
        row['to_gate_west'] = field[gates[[g[0] for g in gates].index('gate_west')][1]]
        row['to_gate_harbor'] = field[gates[[g[0] for g in gates].index('gate_harbor')][1]]
        # доля пути до C, которую видно с C (без телепортов: путь пешком)
        mcp = MCP_Geometric(costs)
        mcp.find_costs([to_cell(x, y) for x, y in spawns])
        path = mcp.traceback(c_cell)
        routes.append((team, path))
        for letter in own:
            mcp_own = MCP_Geometric(costs)
            mcp_own.find_costs([to_cell(x, y) for x, y in spawns])
            routes.append((team, mcp_own.traceback(to_cell(*beacons[letter]))))
        visible = 0
        for prow, pcol in path:
            count = max(abs(prow - c_cell[0]), abs(pcol - c_cell[1]))
            if count == 0:
                visible += 1
                continue
            rows = np.linspace(prow, c_cell[0], count + 1).round().astype(int)
            cols = np.linspace(pcol, c_cell[1], count + 1).round().astype(int)
            if not opaque[rows, cols].any():
                visible += 1
        row['visible_from_c'] = visible / len(path)
        # укрытия у своих маяков: доля клеток круга радиусом 450 вокруг маяка, закрытых от
        # линии маяк - центр (непрозрачное на пути взгляда с C)
        report.append(row)

    labels = ['own_west', 'own_east', 'center', 'enemy_west', 'enemy_east', 'own_west_walk', 'own_east_walk',
              'center_walk', 'enemy_west_walk', 'enemy_east_walk', 'west_to_c', 'east_to_c', 'to_cave',
              'to_gate_west', 'to_gate_harbor', 'visible_from_c']
    print('%-18s %10s %10s %8s' % ('', 'blue', 'red', 'diff'))
    worst = 0
    for label in labels:
        blue, red = report[0][label], report[1][label]
        if label == 'visible_from_c':
            print('%-18s %9.0f%% %9.0f%% %7.0f%%' % (label, blue * 100, red * 100, (red - blue) * 100))
        else:
            diff = (red - blue) / blue * 100
            worst = max(worst, abs(diff))
            print('%-18s %10.0f %10.0f %7.1f%%' % (label, blue, red, diff))
    print('largest path difference: %.1f%%' % worst)

    if len(sys.argv) > 1:
        plan(solid, sea, blocked, routes, sys.argv[1])
    return worst


def plan(solid, sea, blocked, routes, path):
    scale = 2
    image = np.zeros((SIZE, SIZE, 3), np.uint8)
    image[...] = (92, 110, 66)
    image[blocked & ~solid & ~sea] = (110, 122, 84)
    image[sea] = (40, 70, 130)
    image[solid] = (60, 50, 40)
    picture = Image.fromarray(image).resize((SIZE * scale, SIZE * scale), Image.NEAREST)
    draw = ImageDraw.Draw(picture)
    project = lambda x, y: ((x + lay.PLAY) / STEP * scale, (lay.PLAY - y) / STEP * scale)
    for x, y, kind, height in lay.TREES:
        radius = height * lay.CROWN_SHARE[kind] / STEP * scale
        cx, cy = project(x, y)
        if radius:
            draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(30, 80, 30))
    for team, route in routes:
        color = (70, 130, 240) if team == 'blue' else (230, 60, 50)
        draw.line([(c * scale + scale / 2, r * scale + scale / 2) for r, c in route[::3]], fill=color, width=2)
    for data in lay.GATES:
        if lay.gate_entry(data) is None:
            ex, ey = project(*lay.gate_exit(data)[0])
            draw.ellipse((ex - 7, ey - 7, ex + 7, ey + 7), outline=(160, 190, 255), width=2)
            continue
        cx, cy = project(*lay.gate_entry(data))
        draw.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=(120, 160, 255))
        ex, ey = project(*lay.gate_exit(lay.gate(data['target']))[0])
        draw.line((cx, cy, ex, ey), fill=(160, 190, 255), width=1)
        draw.text((cx + 8, cy - 6), data['name'], fill=(220, 230, 255))
    for letter, x, y in lay.BEACONS:
        radius = lay.BEACON_RADIUS / STEP * scale
        cx, cy = project(x, y)
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(240, 240, 240), width=2)
        draw.text((cx - 4, cy - 6), letter.upper(), fill=(255, 255, 255))
    for sign, color in ((1, (70, 130, 240)), (-1, (230, 60, 50))):
        for x in lay.SPAWN_XS:
            cx, cy = project(x, lay.SPAWN_Y * sign)
            draw.ellipse((cx - 6, cy - 6, cx + 6, cy + 6), fill=color)
    picture.save(path)
    print('plan:', path)


if __name__ == '__main__':
    main()
