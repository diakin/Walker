"""Проверка баланса карты «Inferno» и план сверху.

python3 inferno_balance.py [plan.png]

По расстановке inferno_layout.py строит сетку проходимости (шаг 10 единиц; стены, постройки,
колонны, баки, скелет, лава - непроходимы; арки выше PASSABLE_ARCH - проходимы; препятствия
расширены на ROBOT_RADIUS) и считает кратчайшие пути (skimage MCP_Geometric):
  - от зоны появления каждой команды до своих маяков, центра и маяков противника;
  - от своих маяков до центра;
  - долю пути до центра, видимую с маяка C (укрытость подхода).
Пары для сравнения: синие A (запад) / B (восток, у лавы) - красные D (запад) / E (восток, у лавы).
"""
import math, sys
import numpy as np
from PIL import Image, ImageDraw
from skimage.graph import MCP_Geometric
from scipy import ndimage

import inferno_layout as lay

STEP = 10
SIZE = int(2 * lay.PLAY / STEP)
COORDS = (np.arange(SIZE) + 0.5) * STEP - lay.PLAY      # x по столбцам, y по строкам (снизу вверх)


def to_cell(x, y):
    return int((lay.PLAY - y) / STEP), int((x + lay.PLAY) / STEP)


def to_world(row, col):
    return COORDS[col], lay.PLAY - (row + 0.5) * STEP


def polygon_mask(points):
    image = Image.new('L', (SIZE, SIZE), 0)
    ImageDraw.Draw(image).polygon([((x + lay.PLAY) / STEP, (lay.PLAY - y) / STEP) for x, y in points], fill=1)
    return np.array(image, dtype=bool)


def wall_polygon(a, b, t0, t1, thick):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    nx, ny = -dy / length * thick / 2, dx / length * thick / 2
    p0 = (a[0] + dx * t0, a[1] + dy * t0)
    p1 = (a[0] + dx * t1, a[1] + dy * t1)
    return [(p0[0] + nx, p0[1] + ny), (p1[0] + nx, p1[1] + ny), (p1[0] - nx, p1[1] - ny), (p0[0] - nx, p0[1] - ny)]


def circle(x, y, radius, sides=24):
    return [(x + radius * math.cos(2 * math.pi * k / sides), y + radius * math.sin(2 * math.pi * k / sides))
            for k in range(sides)]


def skeleton_parts():
    """основные части скелета для коллизии и плана (как в make_inferno_skeleton.py): череп,
    грудная клетка, таз; кости рук и ног - низкие, проходимые"""
    ox, oy = lay.SKELETON['origin']
    length = lay.SKELETON['length']
    skull = circle(ox - length * 0.42, oy, length * 0.11)
    ribs = [(ox - length * 0.30, oy - length * 0.15), (ox + length * 0.02, oy - length * 0.17),
            (ox + length * 0.02, oy + length * 0.17), (ox - length * 0.30, oy + length * 0.15)]
    pelvis = circle(ox + length * 0.16, oy, length * 0.08)
    return [skull, ribs, pelvis]


def obstacle_masks():
    """(непроходимое, непрозрачное для взгляда)"""
    solid = np.zeros((SIZE, SIZE), bool)
    opaque = np.zeros((SIZE, SIZE), bool)
    for kind, data in lay.ELEMENTS:
        if kind == 'wall':
            length, pieces, cuts = lay.wall_segments(data)
            broken = data.get('broken')
            for t0, t1 in pieces:
                mask = polygon_mask(wall_polygon(data['a'], data['b'], t0, t1, data['thick']))
                solid |= mask
                opaque |= mask
            for t0, t1, height in cuts:
                if height < lay.PASSABLE_ARCH:
                    solid |= polygon_mask(wall_polygon(data['a'], data['b'], t0, t1, data['thick']))
        elif kind == 'box':
            mask = polygon_mask(data['points'])
            solid |= mask
            if data['height'] >= 70:
                opaque |= mask
        elif kind in ('pillar', 'tank'):
            mask = polygon_mask(circle(data['x'], data['y'], data['radius']))
            solid |= mask
            opaque |= mask
    for part in skeleton_parts():
        mask = polygon_mask(part)
        solid |= mask
        opaque |= mask
    world_x, world_y = np.meshgrid(COORDS, lay.PLAY - (np.arange(SIZE) + 0.5) * STEP)
    rim = np.vectorize(lay.rim_x)(world_y[:, 0])
    lava = world_x > rim[:, None]
    return solid, opaque, lava


def main():
    solid, opaque, lava = obstacle_masks()
    blocked = ndimage.binary_dilation(solid | lava, iterations=int(math.ceil(lay.ROBOT_RADIUS / STEP)))
    # край поля
    edge = int(math.ceil(lay.ROBOT_RADIUS / STEP))
    blocked[:edge, :] = blocked[-edge:, :] = blocked[:, :edge] = blocked[:, -edge:] = True
    costs = np.where(blocked, np.inf, 1.0)
    beacons = {letter: (x, y) for letter, x, y in lay.BEACONS}

    def distances_from(points):
        mcp = MCP_Geometric(costs)
        starts = [to_cell(x, y) for x, y in points]
        cumulative, _ = mcp.find_costs(starts)
        return cumulative * STEP, mcp

    def path_to(mcp, x, y):
        return mcp.traceback(to_cell(x, y))

    report = []
    routes = []
    exposure = {}
    c_row, c_col = to_cell(*beacons['c'])
    for team, sign, own, enemy in (('blue', 1, 'ab', 'de'), ('red', -1, 'de', 'ab')):
        spawns = [(x * sign, lay.SPAWN_Y * sign) for x in lay.SPAWN_XS]
        field, mcp = distances_from(spawns)
        row = {'team': team}
        for label, letter in (('own_west', own[0]), ('own_east', own[1]), ('center', 'c'),
                              ('enemy_west', enemy[0]), ('enemy_east', enemy[1])):
            x, y = beacons[letter]
            row[label] = field[to_cell(x, y)]
            if label in ('own_west', 'own_east', 'center'):
                routes.append((team, path_to(mcp, x, y)))
        for label, letter in (('west_to_c', own[0]), ('east_to_c', own[1])):
            beacon_field, _ = distances_from([beacons[letter]])
            row[label] = beacon_field[c_row, c_col]
        # доля пути до C, которую видно с C (на высоте робота; стены и постройки выше 70 - заслон)
        path = path_to(mcp, *beacons['c'])
        visible = 0
        for prow, pcol in path:
            count = max(abs(prow - c_row), abs(pcol - c_col))
            if count == 0:
                visible += 1
                continue
            rows = np.linspace(prow, c_row, count + 1).round().astype(int)
            cols = np.linspace(pcol, c_col, count + 1).round().astype(int)
            if not opaque[rows, cols].any():
                visible += 1
        row['visible_from_c'] = visible / len(path)
        report.append(row)

    labels = ['own_west', 'own_east', 'center', 'enemy_west', 'enemy_east', 'west_to_c', 'east_to_c', 'visible_from_c']
    print('%-16s %10s %10s %8s' % ('', 'blue', 'red', 'diff'))
    for label in labels:
        blue, red = report[0][label], report[1][label]
        if label == 'visible_from_c':
            print('%-16s %9.0f%% %9.0f%% %7.0f%%' % (label, blue * 100, red * 100, (red - blue) * 100))
        else:
            print('%-16s %10.0f %10.0f %7.1f%%' % (label, blue, red, (red - blue) / blue * 100))

    if len(sys.argv) > 1:
        plan(solid, lava, blocked, routes, sys.argv[1])


def plan(solid, lava, blocked, routes, path):
    scale = 2
    image = np.zeros((SIZE, SIZE, 3), np.uint8)
    image[...] = (88, 74, 58)
    image[blocked & ~solid & ~lava] = (104, 88, 70)
    image[lava] = (226, 90, 20)
    image[solid] = (40, 38, 40)
    picture = Image.fromarray(image).resize((SIZE * scale, SIZE * scale), Image.NEAREST)
    draw = ImageDraw.Draw(picture)
    project = lambda x, y: ((x + lay.PLAY) / STEP * scale, (lay.PLAY - y) / STEP * scale)
    for team, route in routes:
        color = (70, 130, 240) if team == 'blue' else (230, 60, 50)
        draw.line([(c * scale + scale / 2, r * scale + scale / 2) for r, c in route[::3]], fill=color, width=2)
    for kind, data in lay.ELEMENTS:     # арки - светлые полосы
        if kind == 'wall':
            length, pieces, cuts = lay.wall_segments(data)
            for t0, t1, height in cuts:
                points = wall_polygon(data['a'], data['b'], t0, t1, data['thick'])
                draw.polygon([project(*point) for point in points], fill=(150, 140, 120))
    for letter, x, y in lay.BEACONS:
        radius = lay.BEACON_RADIUS / STEP * scale
        cx, cy = project(x, y)
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(240, 240, 240), width=2)
        draw.text((cx - 4, cy - 6), letter.upper(), fill=(255, 255, 255))
    for sign, color in ((1, (70, 130, 240)), (-1, (230, 60, 50))):
        for x in lay.SPAWN_XS:
            cx, cy = project(x * sign, lay.SPAWN_Y * sign)
            draw.ellipse((cx - 6, cy - 6, cx + 6, cy + 6), fill=color)
    picture.save(path)
    print('plan:', path)


if __name__ == '__main__':
    main()
