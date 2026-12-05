#!/usr/bin/env python3
"""Проверка баланса карты «Золотые шпили» на плоской сетке (05.12.2026).

python3 walker/tools/spires_balance.py [картинка.png] [отчёт.md]

Карта не симметрична, поэтому равенство команд проверяется числами. Для каждой пары мест,
которые при повороте на 180° переходят друг в друга (A и E, B и D, подходы к C), считается:

  путь        — длина кратчайшего пути робота от середины своей зоны появления до круга
                маяка (обход построек с запасом на корпус, подъём на террасы только по пандусам);
  обзор       — доля проходимых клеток в радиусе 700 вокруг маяка, видимых с маяка
                (высота глаз 60 над полом; закрывают постройки выше линии взгляда);
  укрытия     — доля клеток в радиусе 450 вокруг маяка не дальше 60 от препятствия,
                закрывающего взгляд (где можно встать за укрытие);
  вход в C    — суммарная ширина пандусов на площадку C, до которых путь от своей зоны
                появления короче, чем от чужой (при разнице меньше 5 % пандус общий).

Разница пар в процентах — в отчёте; цель — не больше 6 %.
"""
import heapq, math, os, sys
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import spires_layout as lay

CELL = 16
EYE = 60
STEP = 18


def grid():
    coords = np.arange(-lay.PLAY + CELL / 2, lay.PLAY, CELL)
    return np.meshgrid(coords, coords)          # [y, x]


def inside_polygon(points, grid_x, grid_y):
    inside = np.zeros(grid_x.shape, dtype=bool)
    count = len(points)
    for index in range(count):
        ax, ay = points[index]
        bx, by = points[(index + 1) % count]
        crosses = ((ay > grid_y) != (by > grid_y))
        with np.errstate(divide='ignore', invalid='ignore'):
            at_x = ax + (grid_y - ay) * (bx - ax) / (by - ay)
        inside ^= crosses & (grid_x < at_x)
    return inside


def segment_distance(grid_x, grid_y, first, second):
    ax, ay = first
    bx, by = second
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = np.clip(((grid_x - ax) * dx + (grid_y - ay) * dy) / length2, 0, 1)
    return np.hypot(grid_x - (ax + t * dx), grid_y - (ay + t * dy))


def build():
    grid_x, grid_y = grid()
    shape = grid_x.shape
    level = np.zeros(shape)                     # высота пола: 0, TERRACE или пандус
    kind = np.zeros(shape, dtype=np.int8)       # 0 плитка, 1 терраса, 2 пандус
    for name in lay.TERRACES:
        mask = inside_polygon(lay.terrace_polygon(name), grid_x, grid_y)
        level[mask] = lay.TERRACE
        kind[mask] = 1
    for name, azimuth, width in lay.RAMPS:
        corners, out, edge = lay.ramp_quad(name, azimuth, width)
        mask = inside_polygon(corners, grid_x, grid_y) & (kind != 1)
        cx, cy = lay.terrace_center(name)
        along = (grid_x - cx) * out[0] + (grid_y - cy) * out[1]
        height = np.clip((edge + lay.RAMP_LENGTH - along) / lay.RAMP_LENGTH, 0, 1) * lay.TERRACE
        level[mask] = height[mask]
        kind[mask] = 2
    blocked = np.zeros(shape, dtype=bool)       # для движения (с запасом на корпус)
    sight = np.zeros(shape)                     # высота верха препятствия (для взгляда), 0 — нет
    for shape_kind, data, height, floor in lay.footprints():
        if shape_kind == 'circle':
            x, y, radius = data
            distance = np.hypot(grid_x - x, grid_y - y) - radius
        else:
            first, second, half = data
            distance = segment_distance(grid_x, grid_y, first, second) - half
        blocked |= distance < lay.ROBOT_RADIUS
        top = floor * lay.TERRACE + height
        sight = np.where(distance < 0, np.maximum(sight, top), sight)
    # стены террас: взгляд с плитки на плитку они не закрывают (48 < 60), движение — только по пандусам
    return grid_x, grid_y, level, kind, blocked, sight


def neighbours():
    return [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
            (-1, -1, math.sqrt(2)), (1, -1, math.sqrt(2)), (-1, 1, math.sqrt(2)), (1, 1, math.sqrt(2))]


def distances(start, level, blocked):
    """кратчайшие пути (единицы) от точки по клеткам: переход, если перепад пола не больше шага."""
    rows, cols = level.shape
    result = np.full(level.shape, np.inf)
    start_col = int((start[0] + lay.PLAY) // CELL)
    start_row = int((start[1] + lay.PLAY) // CELL)
    result[start_row, start_col] = 0
    queue = [(0.0, start_row, start_col)]
    moves = neighbours()
    while queue:
        cost, row, col = heapq.heappop(queue)
        if cost > result[row, col]:
            continue
        for d_row, d_col, length in moves:
            next_row, next_col = row + d_row, col + d_col
            if not (0 <= next_row < rows and 0 <= next_col < cols) or blocked[next_row, next_col]:
                continue
            if abs(level[next_row, next_col] - level[row, col]) > STEP * length:
                continue
            new_cost = cost + length * CELL
            if new_cost < result[next_row, next_col]:
                result[next_row, next_col] = new_cost
                heapq.heappush(queue, (new_cost, next_row, next_col))
    return result


def visible_from(origin, level, sight, grid_x, grid_y, radius):
    """видимые клетки в радиусе: луч по клеткам, взгляд закрывает препятствие выше линии глаз."""
    ox, oy = origin
    col0 = int((ox + lay.PLAY) // CELL)
    row0 = int((oy + lay.PLAY) // CELL)
    eye0 = level[row0, col0] + EYE
    rows, cols = level.shape
    visible = np.zeros(level.shape, dtype=bool)
    near = np.hypot(grid_x - ox, grid_y - oy) <= radius
    for row, col in zip(*np.nonzero(near)):
        eye1 = level[row, col] + EYE
        steps = max(abs(row - row0), abs(col - col0))
        clear = True
        for step in range(1, steps):
            t = step / steps
            r = int(round(row0 + (row - row0) * t))
            c = int(round(col0 + (col - col0) * t))
            if sight[r, c] > eye0 + (eye1 - eye0) * t:
                clear = False
                break
        visible[row, col] = clear
    return visible, near


def beacon_metrics(name, level, blocked, sight, grid_x, grid_y, fields):
    x, y = lay.BEACONS[name]
    circle = np.hypot(grid_x - x, grid_y - y) <= lay.BEACON_RADIUS - 20
    paths = {team: float(np.min(field[circle])) for team, field in fields.items()}
    visible, near = visible_from((x, y), level, sight, grid_x, grid_y, 700)
    walkable = near & ~blocked
    openness = visible[walkable].mean()
    # укрытия: клетки около препятствий, закрывающих взгляд
    blockers = sight > EYE + 10
    from scipy.ndimage import distance_transform_edt
    distance = distance_transform_edt(~blockers) * CELL
    ring = (np.hypot(grid_x - x, grid_y - y) <= 450) & ~blocked
    cover = (distance[ring] <= 60).mean()
    return paths, openness, cover


def center_entries(fields):
    """ширина пандусов C, ближних к каждой команде."""
    widths = {'north': 0.0, 'south': 0.0}
    for name, azimuth, width in lay.RAMPS:
        if name != 'center':
            continue
        corners, out, edge = lay.ramp_quad(name, azimuth, width)
        foot = (out[0] * (edge + lay.RAMP_LENGTH + 24), out[1] * (edge + lay.RAMP_LENGTH + 24))
        col = int((foot[0] + lay.PLAY) // CELL)
        row = int((foot[1] + lay.PLAY) // CELL)
        north, south = fields['north'][row, col], fields['south'][row, col]
        if abs(north - south) < 0.05 * min(north, south):		# почти поровну — общий
            widths['north'] += width / 2
            widths['south'] += width / 2
        elif north < south:
            widths['north'] += width
        else:
            widths['south'] += width
    return widths


def percent(first, second):
    return 100.0 * abs(first - second) / max(abs(first), abs(second), 1e-9)


def main():
    grid_x, grid_y, level, kind, blocked, sight = build()
    fields = {'north': distances((0, lay.SPAWN_Y), level, blocked), 'south': distances((0, -lay.SPAWN_Y), level, blocked)}
    metrics = {name: beacon_metrics(name, level, blocked, sight, grid_x, grid_y, fields) for name in lay.BEACONS}
    rows = []
    def pair(label, first, second, value_first, value_second, unit=''):
        rows.append((label, first, value_first, second, value_second, percent(value_first, value_second), unit))
    # свои маяки: север — A, B; юг — E, D (A↔E, B↔D)
    pair('путь к своему маяку', 'синие → A', 'красные → E', metrics['a'][0]['north'], metrics['e'][0]['south'])
    pair('путь к своему маяку', 'синие → B', 'красные → D', metrics['b'][0]['north'], metrics['d'][0]['south'])
    pair('путь к центру', 'синие → C', 'красные → C', metrics['c'][0]['north'], metrics['c'][0]['south'])
    pair('путь к чужому маяку', 'синие → E', 'красные → A', metrics['e'][0]['north'], metrics['a'][0]['south'])
    pair('путь к чужому маяку', 'синие → D', 'красные → B', metrics['d'][0]['north'], metrics['b'][0]['south'])
    pair('обзор с маяка', 'A', 'E', metrics['a'][1], metrics['e'][1])
    pair('обзор с маяка', 'B', 'D', metrics['b'][1], metrics['d'][1])
    pair('укрытия у маяка', 'A', 'E', metrics['a'][2], metrics['e'][2])
    pair('укрытия у маяка', 'B', 'D', metrics['b'][2], metrics['d'][2])
    entries = center_entries(fields)
    pair('ширина входов в C', 'синие', 'красные', entries['north'], entries['south'])
    # подход к C: обзор с C на северную и южную половины
    visible, near = visible_from((0, 0), level, sight, grid_x, grid_y, 900)
    walkable = near & ~blocked
    north_half, south_half = walkable & (grid_y > 0), walkable & (grid_y < 0)
    pair('обзор с C на свою половину', 'север', 'юг', visible[north_half].mean(), visible[south_half].mean())
    lines = ['| что | синие | | красные | | разница |', '|---|---|---|---|---|---|']
    worst = 0.0
    for label, first, value_first, second, value_second, diff, _ in rows:
        format_value = (lambda value: f'{value:.0f}') if value_first > 2 else (lambda value: f'{value:.2f}')
        lines.append(f'| {label} | {first} | {format_value(value_first)} | {second} | {format_value(value_second)} | {diff:.1f} % |')
        worst = max(worst, diff)
    report = '\n'.join(lines) + f'\n\nНаибольшая разница: {worst:.1f} %\n'
    print(report)
    # картинка плана
    image_path = sys.argv[1] if len(sys.argv) > 1 else '/tmp/spires_plan.png'
    scale = 1
    rgb = np.zeros(level.shape + (3,), dtype=np.uint8)
    rgb[...] = (196, 168, 112)
    rgb[kind == 1] = (226, 200, 140)
    rgb[kind == 2] = (210, 184, 126)
    rgb[blocked] = (150, 120, 70)
    rgb[sight > 0] = (70, 50, 30)
    image = Image.fromarray(rgb[::-1]).resize((level.shape[1] * 3, level.shape[0] * 3), Image.NEAREST)
    draw = ImageDraw.Draw(image)
    def to_px(x, y):
        return ((x + lay.PLAY) / CELL * 3, (lay.PLAY - y) / CELL * 3)
    for name, (x, y) in lay.BEACONS.items():
        radius = lay.BEACON_RADIUS / CELL * 3
        px, py = to_px(x, y)
        draw.ellipse([px - radius, py - radius, px + radius, py + radius], outline=(30, 160, 230), width=3)
        draw.text((px - 4, py - 6), name.upper(), fill=(0, 0, 0))
    for team, sign, color in (('north', 1, (40, 90, 230)), ('south', -1, (220, 50, 40))):
        for x in lay.SPAWN_XS:
            px, py = to_px(x * sign, lay.SPAWN_Y * sign)
            draw.rectangle([px - 4, py - 4, px + 4, py + 4], fill=color)
    image.save(image_path)
    if len(sys.argv) > 2:
        with open(sys.argv[2], 'w', encoding='utf-8') as file:
            file.write(report)
    return worst


if __name__ == '__main__':
    main()
