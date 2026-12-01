#!/usr/bin/env python3
"""
Бронзовая статуя бегуна для «Стройки» (01.12.2026): ждёт установки рядом с недостроенным
постаментом. Своя фигура (вымышленный спортсмен), не копия чьего-либо памятника.

    make_site_statue.py <папка данных>      -> models/sitestatue/athlete.glb и пустой
                                             scripts/walker_site_statue.shader (запекание
                                             bake_weapons.py, как у техники)
    make_site_statue.py --preview <png>      виды сбоку, спереди и сверху для проверки позы

Поза: бег, левая нога впереди на всей стопе, правая отталкивается носком; правая рука поднята
вперёд-вверх с лавровым венком, левая согнута и отведена назад; корпус наклонён вперёд на 10°.
Майка и короткие шорты угадываются по объёму. Рост до макушки 90 единиц (20 м при 4,5 единицы
на метр), с венком 110. Под ногами отлитая заодно бронзовая плита.

Форма - одно гладкое тело: поле расстояний из эллипсоидов и конических капсул, сглаженное
объединение (как мышцы под кожей), поверхность - marching cubes (skimage), упрощение до
TRIANGLES треугольников (meshoptimizer), нормали - по градиенту поля. Материал 'bronze'
(bake_weapons.py: металл, патина в углублениях нет - износ 0).
"""
import json
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

VOXEL = 0.55
SMOOTH = 2.2                    # радиус сглаживания стыков, единицы
TRIANGLES = 36000
FOLDER = 'models/sitestatue'
BASE = (-24.0, -11.0, -5.0, 27.0, 13.0, 0.0)     # бронзовая плита: x0 y0 z0 x1 y1 z1


# ---------------------------------------------------------------- поле расстояний

def round_cone(points, start, end, radius_start, radius_end):
    """коническая капсула от start (радиус radius_start) до end"""
    start = np.asarray(start, dtype=float)
    axis = np.asarray(end, dtype=float) - start
    length2 = axis @ axis
    share = np.clip(((points - start) @ axis) / length2, 0, 1)
    nearest = start + share[:, None] * axis
    return np.linalg.norm(points - nearest, axis=1) - (radius_start + (radius_end - radius_start) * share)


def ellipsoid(points, center, radii, pitch=0.0, yaw=0.0):
    """эллипсоид; pitch - наклон вокруг оси y (нос вниз положительный), yaw - поворот вокруг z"""
    offset = points - np.asarray(center, dtype=float)
    if yaw:
        cos, sin = math.cos(-yaw), math.sin(-yaw)
        offset = np.stack([cos * offset[:, 0] - sin * offset[:, 1], sin * offset[:, 0] + cos * offset[:, 1], offset[:, 2]], axis=1)
    if pitch:
        cos, sin = math.cos(pitch), math.sin(pitch)
        offset = np.stack([cos * offset[:, 0] - sin * offset[:, 2], offset[:, 1], sin * offset[:, 0] + cos * offset[:, 2]], axis=1)
    radii = np.asarray(radii, dtype=float)
    scaled = np.linalg.norm(offset / radii, axis=1)
    return (scaled - 1.0) * radii.min()


def torus_x(points, center, radius, tube):
    """кольцо в плоскости y-z (смотрит вперёд по x)"""
    offset = points - np.asarray(center, dtype=float)
    ring = np.hypot(offset[:, 1], offset[:, 2]) - radius
    return np.hypot(ring, offset[:, 0]) - tube


def box(points, x0, y0, z0, x1, y1, z1, rounding=0.6):
    center = np.array([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2])
    half = np.array([(x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2]) - rounding
    q = np.abs(points - center) - half
    return np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(axis=1), 0) - rounding


def smooth_union(first, second, k=SMOOTH):
    h = np.clip(0.5 + 0.5 * (second - first) / k, 0, 1)
    return second * (1 - h) + first * h - k * h * (1 - h)


# ---------------------------------------------------------------- фигура

PELVIS = (0.5, 0.0, 49.0)
NECK = (6.0, 0.0, 76.0)
HEAD = (8.6, 0.0, 84.4)
LEAN = math.radians(10)


def body(points):
    parts = []
    add = parts.append
    # корпус: грудь, мышцы груди, живот, таз (шорты), ягодицы
    add(ellipsoid(points, (3.9, 0, 66.5), (7.0, 10.6, 8.8), LEAN))
    for side in (-1, 1):
        add(ellipsoid(points, (9.4, side * 4.6, 67.8), (2.6, 4.4, 3.2), LEAN))
    add(ellipsoid(points, (2.4, 0, 57.5), (5.6, 7.8, 7.0), LEAN * 0.6))
    add(ellipsoid(points, (0.6, 0, 49.5), (6.2, 8.8, 6.0)))
    for side in (-1, 1):
        add(ellipsoid(points, (-3.4, side * 3.9, 47.0), (3.4, 3.6, 4.0)))
    # шея, трапеции, голова: череп, челюсть, нос, надбровье, уши, волосы
    add(round_cone(points, (5.4, 0, 73.0), (7.8, 0, 80.5), 3.3, 2.8))
    for side in (-1, 1):
        add(round_cone(points, (5.0, 0, 75.4), (4.4, side * 9.6, 72.6), 3.0, 2.4))
    add(ellipsoid(points, HEAD, (4.7, 3.9, 5.2), -0.12))
    add(ellipsoid(points, (11.0, 0, 81.0), (3.0, 3.1, 3.0)))
    add(ellipsoid(points, (13.4, 0, 84.0), (1.2, 0.8, 1.7), -0.3))
    add(ellipsoid(points, (12.6, 0, 86.4), (1.2, 3.4, 0.9)))
    for side in (-1, 1):
        add(ellipsoid(points, (8.6, side * 4.2, 84.0), (1.0, 0.6, 1.6)))
    add(ellipsoid(points, (7.6, 0, 86.4), (4.9, 4.3, 4.3), -0.2))
    # руки: дельты, плечо, предплечье, кисть; правая (y < 0) поднята с венком, левая назад
    arms = [(-1, (5.0, -11.0, 73.0), (10.4, -14.4, 85.0), (13.4, -15.2, 95.8), (13.8, -15.4, 98.3)),
            (1, (4.6, 11.0, 73.0), (-4.4, 13.8, 63.2), (1.2, 14.8, 55.6), (2.6, 15.1, 53.8))]
    for side, shoulder, elbow, wrist, fist in arms:
        add(ellipsoid(points, shoulder, (4.2, 4.0, 4.2)))
        add(round_cone(points, shoulder, elbow, 3.3, 2.5))
        middle = np.add(shoulder, elbow) / 2 + np.array([0.6, 0, 0])
        add(ellipsoid(points, middle, (3.0, 2.8, 4.0)))                 # бицепс
        add(round_cone(points, elbow, wrist, 2.6, 1.7))
        add(ellipsoid(points, fist, (2.1, 1.7, 2.5)))
    # ноги: бедро с квадрицепсом, голень с икрой, стопа; левая впереди, правая толкается
    legs = [(1, (0.6, 5.2, 47.5), (11.0, 5.6, 29.0), (12.2, 5.9, 5.4), (10.6, 5.9, 1.9), (19.6, 6.1, 1.5)),
            (-1, (0.6, -5.2, 47.5), (-6.2, -5.2, 27.2), (-17.0, -5.4, 9.4), (-18.6, -5.4, 8.6), (-12.0, -5.4, 1.4))]
    for side, hip, knee, ankle, heel, toe in legs:
        add(round_cone(points, hip, knee, 5.4, 3.5))
        thigh_middle = np.add(hip, knee) / 2
        add(ellipsoid(points, thigh_middle + np.array([1.2, 0, 0]), (3.9, 3.8, 6.4), math.atan2(knee[0] - hip[0], hip[2] - knee[2])))
        add(round_cone(points, knee, ankle, 3.4, 2.0))
        calf = np.add(knee, np.subtract(ankle, knee) * 0.28)
        direction = np.subtract(ankle, knee)
        back = np.array([-direction[2], 0, direction[0]]); back /= np.linalg.norm(back)
        add(ellipsoid(points, calf - back * 1.4, (3.2, 2.9, 5.4), math.atan2(direction[0], -direction[2])))
        add(round_cone(points, heel, toe, 1.9, 1.5))
        add(round_cone(points, ankle, heel, 1.9, 1.8))
    field = parts[0]
    for part in parts[1:]:
        field = smooth_union(field, part)
    # лавровый венок в правой руке: кольцо и листья, без сглаживания с телом
    ring_center = np.array([14.4, -15.6, 104.0])
    wreath = torus_x(points, ring_center, 5.4, 0.9)
    for index in range(18):
        angle = 2 * math.pi * index / 18
        for offset in (-0.8, 0.8):
            leaf = ring_center + np.array([offset, 5.4 * math.cos(angle), 5.4 * math.sin(angle)])
            wreath = smooth_union(wreath, ellipsoid(points, leaf, (0.6, 1.0, 1.9), 0.0, angle + offset), 0.5)
    field = smooth_union(field, wreath, 0.8)
    field = np.minimum(field, box(points, *BASE))
    return field


def surface():
    from skimage.measure import marching_cubes
    from scipy.ndimage import map_coordinates
    low = np.array([-30.0, -24.0, -7.0])
    high = np.array([32.0, 24.0, 113.0])
    xs, ys, zs = (np.arange(low[i], high[i] + VOXEL, VOXEL) for i in range(3))
    grid = np.stack(np.meshgrid(xs, ys, zs, indexing='ij'), axis=-1).reshape(-1, 3)
    values = np.empty(len(grid))
    for start in range(0, len(grid), 400000):
        values[start:start + 400000] = body(grid[start:start + 400000])
    volume = values.reshape(len(xs), len(ys), len(zs))
    verts, faces, _, _ = marching_cubes(volume, 0.0, spacing=(VOXEL, VOXEL, VOXEL))
    verts = verts + low
    faces = faces[:, ::-1]          # наружу
    import meshoptimizer
    indices = faces.astype(np.uint32).ravel()
    destination = np.zeros_like(indices)
    count = meshoptimizer.simplify(destination, indices, verts.astype(np.float32), target_index_count=TRIANGLES * 3,
                                   target_error=0.02)
    faces = destination[:count].reshape(-1, 3)
    used = np.unique(faces)
    remap = np.full(len(verts), -1)
    remap[used] = np.arange(len(used))
    verts = verts[used]
    faces = remap[faces]
    gradient = np.gradient(volume, VOXEL)
    coords = ((verts - low) / VOXEL).T
    normals = np.stack([map_coordinates(component, coords, order=1) for component in gradient], axis=1)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True) + 1e-9
    return verts, normals, faces


def preview(path, verts, faces):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    figure = plt.figure(figsize=(15, 7))
    for index, (elevation, azimuth, title) in enumerate(((5, -90, 'сбоку (слева)'), (5, 0, 'спереди'), (25, -50, 'три четверти'))):
        axis = figure.add_subplot(1, 3, index + 1, projection='3d')
        triangles = verts[faces]
        light = np.array([0.4, -0.5, 0.75]); light /= np.linalg.norm(light)
        normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-9
        shade = np.clip(normal @ light, 0, 1) * 0.75 + 0.25
        colors = np.outer(shade, [0.55, 0.40, 0.25])
        axis.add_collection3d(Poly3DCollection(triangles, facecolors=colors, edgecolor='none'))
        axis.set_xlim(-35, 35); axis.set_ylim(-35, 35); axis.set_zlim(-5, 115)
        axis.set_box_aspect((70, 70, 120))
        axis.view_init(elevation, azimuth)
        axis.set_title(title)
        axis.axis('off')
    figure.savefig(path, dpi=80, bbox_inches='tight')


def write(out, verts, normals, faces):
    import make_robots as mr
    part = mr.Part()
    part.add('bronze', verts, normals, verts[:, [0, 2]] / 32.0, faces)
    root = mr.Node('athlete', (0, 0, 0), part)
    folder = os.path.join(out, FOLDER)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, 'athlete.glb')
    mr.write_glb(path, root, [], 1.0, FOLDER)
    data = open(path, 'rb').read()
    length = struct.unpack('<I', data[12:16])[0]
    document = json.loads(data[20:20 + length])
    binary = data[20 + length + 8:]
    document['asset'].setdefault('extras', {}).update({'walker_no_muzzle': True, 'walker_ground_dirt': 0})
    text = json.dumps(document, separators=(',', ':')).encode()
    text += b' ' * ((4 - len(text) % 4) % 4)
    with open(path, 'wb') as handle:
        handle.write(struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(text) + 8 + len(binary)))
        handle.write(struct.pack('<II', len(text), 0x4E4F534A)); handle.write(text)
        handle.write(struct.pack('<II', len(binary), 0x004E4942)); handle.write(binary)
    shader = os.path.join(out, 'scripts', 'walker_site_statue.shader')
    os.makedirs(os.path.dirname(shader), exist_ok=True)
    if not os.path.exists(shader):
        open(shader, 'w').write('// WALKER: statue of wk_site (make_site_statue.py, bake_weapons.py)\n')
    print(f'athlete: {len(faces)} triangles, height {verts[:, 2].max():.1f}')


def main(argv):
    if len(argv) == 3 and argv[1] == '--preview':
        verts, normals, faces = surface()
        preview(argv[2], verts, faces)
        print(f'{len(faces)} triangles, bounds {verts.min(axis=0).round(1)} {verts.max(axis=0).round(1)}')
        return 0
    if len(argv) == 2:
        verts, normals, faces = surface()
        write(argv[1], verts, normals, faces)
        return 0
    print(__doc__)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
