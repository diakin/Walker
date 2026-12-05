#!/usr/bin/env python3
"""Проверка баланса карты «Улей» (wk_hive) на сетке, 05.12.2026.

python3 walker/tools/hive_balance.py [план.png] [отчёт.md]

Как orbital_balance.py (время прихода, поддержка огнём, укрытия, оценка удержания, итог по
трём лучшим маякам, зона появления на виду), но пол — рельеф hive_layout.height, а не палубы:
  - подъём, если перепад не больше шага (18) или уклон не круче 1 (как MIN_WALK_NORMAL 0.7);
    вниз — с любой высоты (с плато D можно спрыгнуть);
  - на слизи шаг стоит в 1 / CREEP_SCALE раз дороже (скорость 60 %);
  - за краем поля (скалы) хода нет.
"""
import heapq, math, os, sys
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hive_layout as lay

CELL = 16
EYE = 60                    # глаза над полом
BODY = 40                   # середина робота над полом
STEP = 18
K7_SPEED = 55.0             # единиц в секунду (g_speed)
OWN_MARGIN = 2.0
FIRE_RANGE = 1800.0
HEIGHT_BONUS = 1.5
FIRE_UNIT = 4000.0          # клеток-весов на единицу оценки
TEAMS = ('blue', 'red')
SPAWN_SIGHT = 1600          # дальше зона появления не считается простреливаемой


def grid():
    coords = np.arange(-lay.PLAY + CELL / 2, lay.PLAY, CELL)
    return np.meshgrid(coords, coords)          # [строка = y, столбец = x]


def polygon_mask(points, grid_x, grid_y):
    result = np.zeros(grid_x.shape, dtype=bool)
    count = len(points)
    for index in range(count):
        ax, ay = points[index]
        bx, by = points[(index + 1) % count]
        crosses = (ay > grid_y) != (by > grid_y)
        with np.errstate(divide='ignore', invalid='ignore'):
            at_x = ax + (grid_y - ay) * (bx - ax) / (by - ay)
        result ^= crosses & (grid_x < at_x)
    return result


def segment_distance(grid_x, grid_y, first, second):
    ax, ay = first
    bx, by = second
    dx, dy = bx - ax, by - ay
    length2 = max(dx * dx + dy * dy, 1e-9)
    t = np.clip(((grid_x - ax) * dx + (grid_y - ay) * dy) / length2, 0, 1)
    return np.hypot(grid_x - (ax + t * dx), grid_y - (ay + t * dy))


def polygon_distance(points, grid_x, grid_y):
    """расстояние до многоугольника (внутри — отрицательное)."""
    distance = np.full(grid_x.shape, np.inf)
    for index in range(len(points)):
        distance = np.minimum(distance, segment_distance(grid_x, grid_y, points[index], points[(index + 1) % len(points)]))
    return np.where(polygon_mask(points, grid_x, grid_y), -distance, distance)


def build():
    grid_x, grid_y = grid()
    level = lay.height(grid_x, grid_y)
    inside = lay.polygon_distance(lay.OUTLINE, grid_x, grid_y) < -lay.ROBOT_RADIUS
    kind = np.where(inside, 0, -1).astype(np.int8)
    creep = lay.creep(grid_x, grid_y) & inside
    kind[creep] = 3
    kind[inside & (level > lay.BASE_Z + 60)] = 1
    blocked = ~inside
    sight = level.copy()
    for shape, data, top in lay.footprints():
        if shape == 'circle':
            x, y, radius = data
            distance = np.hypot(grid_x - x, grid_y - y) - radius
        else:
            first, second, half = data
            distance = segment_distance(grid_x, grid_y, first, second) - half
        blocked |= distance < lay.ROBOT_RADIUS
        base = lay.floor_at(*(data[:2] if shape == 'circle' else data[0]))
        sight = np.where(distance < 0, np.maximum(sight, base + top), sight)
    return grid_x, grid_y, level, kind, blocked, sight


def to_cell(x, y):
    return int((y + lay.PLAY) // CELL), int((x + lay.PLAY) // CELL)


MOVES = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
         (-1, -1, math.sqrt(2)), (1, -1, math.sqrt(2)), (-1, 1, math.sqrt(2)), (1, 1, math.sqrt(2))]


def distances(starts, level, blocked, kind=None):
    """кратчайшие пути (в единицах пути по твёрдой земле) от нескольких точек: подъём — шаг или
    уклон не круче 1, вниз — любой перепад; на слизи дороже в 1 / CREEP_SCALE раз."""
    rows, cols = level.shape
    result = np.full(level.shape, np.inf)
    creep_cost = np.where(kind == 3, 1.0 / lay.CREEP_SCALE, 1.0) if kind is not None else np.ones(level.shape)
    queue = []
    for x, y in starts:
        row, col = to_cell(x, y)
        result[row, col] = 0
        queue.append((0.0, row, col))
    heapq.heapify(queue)
    while queue:
        cost, row, col = heapq.heappop(queue)
        if cost > result[row, col]:
            continue
        here = level[row, col]
        for d_row, d_col, length in MOVES:
            next_row, next_col = row + d_row, col + d_col
            if not (0 <= next_row < rows and 0 <= next_col < cols) or blocked[next_row, next_col]:
                continue
            rise = level[next_row, next_col] - here
            if rise > max(STEP, length * CELL * 1.0):
                continue
            new_cost = cost + length * CELL * 0.5 * (creep_cost[row, col] + creep_cost[next_row, next_col])
            if new_cost < result[next_row, next_col]:
                result[next_row, next_col] = new_cost
                heapq.heappush(queue, (new_cost, next_row, next_col))
    return result


def circle_samples(x, y, radius, count=8):
    points = [(x, y)]
    for index in range(count):
        angle = 2 * math.pi * index / count
        points.append((x + radius * 0.66 * math.cos(angle), y + radius * 0.66 * math.sin(angle)))
    return points


def visibility_to(points, level, sight, grid_x, grid_y, candidates):
    """доля точек (на высоте середины робота), видимых с глаз каждой клетки-кандидата."""
    rows, cols = level.shape
    cand_rows, cand_cols = np.nonzero(candidates)
    eye = level[cand_rows, cand_cols] + EYE
    from_x = grid_x[cand_rows, cand_cols]
    from_y = grid_y[cand_rows, cand_cols]
    seen = np.zeros(len(cand_rows))
    if len(cand_rows) == 0:
        return np.zeros(level.shape)
    for px, py in points:
        target_row, target_col = to_cell(px, py)
        target_z = level[target_row, target_col] + BODY
        length = np.hypot(px - from_x, py - from_y)
        steps = int(np.max(length) / (CELL * 0.75)) + 2
        clear = np.ones(len(cand_rows), dtype=bool)
        for step in range(1, steps):
            t = step / steps
            sx = from_x + (px - from_x) * t
            sy = from_y + (py - from_y) * t
            sz = eye + (target_z - eye) * t
            row = np.clip(((sy + lay.PLAY) // CELL).astype(int), 0, rows - 1)
            col = np.clip(((sx + lay.PLAY) // CELL).astype(int), 0, cols - 1)
            # клетка самой цели и клетка глаз не закрывают
            near_target = (np.abs(row - target_row) <= 1) & (np.abs(col - target_col) <= 1)
            clear &= (sight[row, col] <= sz) | near_target
        seen += clear
    result = np.zeros(level.shape)
    result[cand_rows, cand_cols] = seen / len(points)
    return result


def cover_share(x, y, level, sight, grid_x, grid_y):
    from scipy.ndimage import distance_transform_edt
    blockers = sight - level > 70
    distance = distance_transform_edt(~blockers) * CELL
    circle = np.hypot(grid_x - x, grid_y - y) <= lay.BEACON_RADIUS
    return float((distance[circle] <= 60).mean())


def analyse(verbose=True):
    grid_x, grid_y, level, kind, blocked, sight = build()
    fields = {team: distances(lay.SPAWNS[team], level, blocked, kind) for team in TEAMS}
    times = {team: fields[team] / K7_SPEED for team in TEAMS}
    walk = ~blocked & (kind >= 0)
    own = {'blue': walk & (times['blue'] + OWN_MARGIN < times['red']),
           'red': walk & (times['red'] + OWN_MARGIN < times['blue'])}
    rows = {}
    for name, (x, y) in lay.BEACONS.items():
        circle = np.hypot(grid_x - x, grid_y - y) <= lay.BEACON_RADIUS - 16
        arrive = {team: float(np.min(times[team][circle])) for team in TEAMS}
        distance = np.hypot(grid_x - x, grid_y - y)
        candidates = walk & (distance > lay.BEACON_RADIUS) & (distance < FIRE_RANGE)
        seen = visibility_to(circle_samples(x, y, lay.BEACON_RADIUS), level, sight, grid_x, grid_y, candidates)
        beacon_floor = lay.floor_at(x, y)
        weight = seen * np.clip(1 - distance / FIRE_RANGE, 0, 1)
        weight = weight * np.where(level > beacon_floor + 60, HEIGHT_BONUS, 1.0)
        fire = {team: float(weight[own[team]].sum()) for team in TEAMS}
        cover = cover_share(x, y, level, sight, grid_x, grid_y)
        hold = {}
        for team in TEAMS:
            enemy = 'red' if team == 'blue' else 'blue'
            hold[team] = (arrive[enemy] - arrive[team]) / 6.0 + (fire[team] - fire[enemy]) / FIRE_UNIT + cover
        rows[name] = {'arrive': arrive, 'fire': fire, 'cover': cover, 'hold': hold, 'floor': beacon_floor}
    totals = {team: sum(sorted((rows[name]['hold'][team] for name in rows), reverse=True)[:3]) for team in TEAMS}
    # зона появления на виду у соперника
    spawn_seen = {}
    for team in TEAMS:
        enemy = 'red' if team == 'blue' else 'blue'
        points = lay.SPAWNS[team]
        near = np.zeros(level.shape, dtype=bool)
        for px, py in points:
            near |= np.hypot(grid_x - px, grid_y - py) < SPAWN_SIGHT
        seen = visibility_to(points, level, sight, grid_x, grid_y, own[enemy] & near)
        spawn_seen[team] = int(np.count_nonzero(seen > 0))
    result = {'rows': rows, 'totals': totals, 'spawn_seen': spawn_seen, 'times': times, 'own': own,
              'grid': (grid_x, grid_y, level, kind, blocked, sight)}
    if verbose:
        print(report(result))
    return result


def report(result):
    rows, totals = result['rows'], result['totals']
    lines = ['| маяк | высота | синие, с (K7) | красные, с | огонь синих | огонь красных | укрытия | держат синие | держат красные |',
             '|---|---|---|---|---|---|---|---|---|']
    for name, row in rows.items():
        lines.append(f"| {name.upper()} | {row['floor'] - lay.BASE_Z:.0f} | "
                     f"{row['arrive']['blue']:.1f} | {row['arrive']['red']:.1f} | {row['fire']['blue']:.0f} | "
                     f"{row['fire']['red']:.0f} | {row['cover']:.2f} | {row['hold']['blue']:+.2f} | {row['hold']['red']:+.2f} |")
    difference = totals['blue'] - totals['red']
    scale = max(abs(totals['blue']), abs(totals['red']), 1e-9)
    lines.append('')
    lines.append(f"Итог (три лучших маяка): синие {totals['blue']:+.2f}, красные {totals['red']:+.2f}, "
                 f"разница {difference:+.2f} ({100 * abs(difference) / scale:.0f} % от большего)")
    lines.append(f"Клеток соперника, откуда видна зона появления: синих {result['spawn_seen']['blue']}, "
                 f"красных {result['spawn_seen']['red']}")
    return '\n'.join(lines)


def plan(result, path):
    grid_x, grid_y, level, kind, blocked, sight = result['grid']
    own = result['own']
    rgb = np.zeros(level.shape + (3,))
    rgb[...] = (60, 50, 46)
    rgb[kind >= 0] = (150, 128, 112)
    rgb[kind == 1] = (188, 166, 140)
    rgb[kind == 3] = (120, 60, 120)
    tint = np.zeros(level.shape + (3,))
    tint[own['blue']] = (0, 0, 60)
    tint[own['red']] = (60, 0, 0)
    rgb = np.where((kind >= 0)[..., None], rgb + tint, rgb)
    rgb[(sight - level > 30) & (kind >= 0)] = (60, 56, 48)
    scale = 3
    image = Image.fromarray(np.clip(rgb[::-1], 0, 255).astype(np.uint8)).resize(
        (level.shape[1] * scale, level.shape[0] * scale), Image.NEAREST)
    draw = ImageDraw.Draw(image)
    def to_px(x, y):
        return ((x + lay.PLAY) / CELL * scale, (lay.PLAY - y) / CELL * scale)
    for name, (x, y) in lay.BEACONS.items():
        radius = lay.BEACON_RADIUS / CELL * scale
        px, py = to_px(x, y)
        draw.ellipse([px - radius, py - radius, px + radius, py + radius], outline=(40, 230, 255), width=3)
        draw.text((px - 4, py - 6), name.upper(), fill=(255, 255, 255))
    for team, color in (('blue', (60, 120, 255)), ('red', (255, 70, 50))):
        for x, y in lay.SPAWNS[team]:
            px, py = to_px(x, y)
            draw.rectangle([px - 5, py - 5, px + 5, py + 5], fill=color)
    image.save(path)


def main():
    result = analyse()
    plan(result, sys.argv[1] if len(sys.argv) > 1 else '/tmp/hive_plan.png')
    if len(sys.argv) > 2:
        with open(sys.argv[2], 'w', encoding='utf-8') as file:
            file.write(report(result) + '\n')
    return result


if __name__ == '__main__':
    main()
