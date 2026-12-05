"""Постройки и текстуры карты «Орбитальная верфь» (wk_orbital), 05.12.2026.

Станция в духе терран StarCraft: тяжёлые угловатые постройки из крашеной стали с бронеплитами,
жёлто-чёрные полосы, тёплый свет окон, ракетные башни, склады-коробки, бункеры, цистерны.
Всё своё: формы и текстуры строят скрипты; ни одна постройка не повторяет оригинал.

Подключается из make_map_orbital.py. Постройки — сетки make_props.Mesh (MD3, misc_model),
q3map освещает их по вершинам. Кромки скруглены: план — скруглённый многоугольник, верх —
фаска (slab), поэтому острых рёбер нет.

  hub        командный центр: восьмигранный корпус на четырёх опорах, надстройка, рубка, антенна
  hangar     ангар: корпус с двускатной крышей, ворота, контрфорсы, вентиляция
  depot      склад-коробка: низкое укрытие с наклонными бортами и полосами по краю
  bunker     бункер: скруглённый корпус с бойницей по кругу
  turret     ракетная башня: колонна и поворотная голова с двумя блоками ракет
  tank       цистерна с кольцами, лестницей и трубами
  container  контейнер (make_props.shipping_container, цвета «Островов»)
  barricade  броневой щит на подкосах
  mast       решётчатая мачта с прожектором
  blastwall  отбойная стена перед зоной появления: контрфорсы, полосы, лампы

Материалы: or_steel, or_steel_dark, or_hazard, or_rust — освещаются; or_window, or_slit,
or_glow_blue, or_glow_red — светятся сами.
"""
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

import make_props as props
import make_spires_props as sp

STEEL, STEEL_DARK, HAZARD, RUST = 'or_steel', 'or_steel_dark', 'or_hazard', 'or_rust'
WINDOW, SLIT, GLOW_BLUE, GLOW_RED = 'or_window', 'or_slit', 'or_glow_blue', 'or_glow_red'
props.TILE.update({STEEL: 160, STEEL_DARK: 128, HAZARD: 48, RUST: 160, WINDOW: 48, SLIT: 64, GLOW_BLUE: 32, GLOW_RED: 16})
EMISSIVE = {WINDOW, SLIT, GLOW_BLUE, GLOW_RED}

LIGHTS = []                 # (x, y, z, яркость, цвет): свет окон и огней (лампы карты)
WARM = (1.0, 0.78, 0.48)
RED = (1.0, 0.25, 0.18)
BLUE = (0.45, 0.70, 1.0)


# ================================================================ планы и протяжки

def rounded_rect(cx, cy, length, width, turn_degrees, corner, per_corner=4):
    """прямоугольник со скруглёнными углами (против часовой стрелки)."""
    corner = min(corner, length / 2 - 0.5, width / 2 - 0.5)
    turn = math.radians(turn_degrees)
    ax, ay = math.cos(turn), math.sin(turn)
    points = []
    for sx, sy, start in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        center_a, center_b = sx * (length / 2 - corner), sy * (width / 2 - corner)
        for step in range(per_corner):
            angle = math.radians(start + 90 * (step + 0.5) / per_corner)
            local_a = center_a + corner * math.cos(angle)
            local_b = center_b + corner * math.sin(angle)
            points.append((cx + local_a * ax - local_b * ay, cy + local_a * ay + local_b * ax))
    return np.array(points)


def rounded_poly(cx, cy, radius, sides, turn_degrees, rounding=0.18, per_corner=3):
    plan = sp.rounded_ngon(sides, radius, rounding, per_corner, math.radians(turn_degrees))
    return plan + np.array([cx, cy])


def inset(plan, amount):
    """сдвиг выпуклого плана внутрь (по биссектрисам)."""
    plan = np.asarray(plan, dtype=float)
    previous = np.roll(plan, 1, axis=0)
    following = np.roll(plan, -1, axis=0)
    def inward(first, second):
        edge = second - first
        normal = np.stack([-edge[:, 1], edge[:, 0]], axis=1)
        return normal / np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
    normal_a = inward(previous, plan)
    normal_b = inward(plan, following)
    bisector = normal_a + normal_b
    bisector /= np.maximum(np.linalg.norm(bisector, axis=1, keepdims=True), 1e-9)
    cosine = np.maximum(np.sum(bisector * normal_b, axis=1, keepdims=True), 0.35)
    return plan + bisector * amount / cosine


def scaled(plan, factor_a, factor_b=None, center=None):
    plan = np.asarray(plan, dtype=float)
    center = plan.mean(axis=0) if center is None else np.asarray(center, dtype=float)
    factor_b = factor_a if factor_b is None else factor_b
    return center + (plan - center) * np.array([factor_a, factor_b])


def ring(plan, z):
    plan = np.asarray(plan, dtype=float)
    return np.column_stack([plan, np.full(len(plan), float(z))])


def stack(mesh, levels, materials, cap=True, cast=True):
    """протяжка по высоте: levels — [(план, z)], materials — материал каждой полосы
    (на одну меньше уровней); верх закрыт материалом последней полосы."""
    rings = np.array([ring(plan, z) for plan, z in levels])
    sp.loft(mesh, materials[0], rings, closed=True, cap_end=cap, band_materials=list(materials))
    if cast:
        props.caster(rings.reshape(-1, 3))
    return rings


def slab(mesh, material, plan, z0, z1, bevel=4.0, top_material=None, cast=True):
    """призма со скруглённым планом и фаской по верху."""
    bevel = min(bevel, (z1 - z0) / 3)
    levels = [(plan, z0), (plan, z1 - bevel), (inset(plan, bevel), z1)]
    return stack(mesh, levels, [material, top_material or material], cast=cast)


def tapered(mesh, material, plan_bottom, plan_top, z0, z1, bevel=4.0, top_material=None, cast=True):
    """призма с наклонными бортами (план внизу и вверху), фаска по верху."""
    bevel = min(bevel, (z1 - z0) / 3)
    middle = z1 - bevel
    t = (middle - z0) / (z1 - z0)
    plan_middle = np.asarray(plan_bottom) * (1 - t) + np.asarray(plan_top) * t
    levels = [(plan_bottom, z0), (plan_middle, middle), (inset(plan_top, bevel), z1)]
    return stack(mesh, levels, [material, top_material or material], cast=cast)


def plate(mesh, material, center, along, outward, length, height, thickness, tilt_degrees=0.0, cast=True):
    """бронеплита: тонкий скруглённый брусок, наклонённый от вертикали наружу на tilt."""
    center = np.asarray(center, dtype=float)
    along = np.array([along[0], along[1], 0.0]); along /= np.linalg.norm(along)
    outward = np.array([outward[0], outward[1], 0.0]); outward /= np.linalg.norm(outward)
    tilt = math.radians(tilt_degrees)
    up = np.array([0, 0, 1.0]) * math.cos(tilt) + outward * math.sin(tilt)
    normal = np.cross(along, up)
    if normal @ outward < 0:
        normal = -normal
    half = np.array([length / 2, height / 2, thickness / 2])
    # сечение-план в осях (along, normal), протяжка вдоль up
    section = rounded_rect(0, 0, length, thickness, 0, min(thickness * 0.45, 6), 3)
    rings = []
    for index, offset in enumerate((-half[1], half[1] - 2.0, half[1])):
        shrink = 1.0 if index < 2 else 0.92
        points = [center + along * a * shrink + normal * b * shrink + up * offset for a, b in section]
        rings.append(points)
    rings = np.array(rings)
    sp.loft(mesh, material, rings, closed=True, cap_start=True, cap_end=True)
    if cast:
        props.caster(rings.reshape(-1, 3))


def cap(mesh, material, center, facing, radius, depth):
    """купол (половина эллипсоида) выпуклостью по facing."""
    facing = np.asarray(facing, dtype=float)
    facing /= np.linalg.norm(facing)
    axis_a, axis_b = sp.orthonormal(facing)
    sp.ellipsoid_cap(mesh, material, center, (axis_a, axis_b, facing), (radius, radius, depth))


def light_box(mesh, material, center, size):
    """маленький огонь (светящийся скруглённый кубик)."""
    x, y, z = center
    plan = rounded_rect(x, y, size, size, 0, size * 0.3, 2)
    slab(mesh, material, plan, z - size / 2, z + size / 2, size * 0.25, cast=False)


# ================================================================ постройки

def hub(x, y, base_z, half, height, turn, detail=True):
    """командный центр: корпус-восьмигранник на четырёх опорах, надстройка, рубка, антенна."""
    mesh = props.Mesh()
    lift = 26.0                         # корпус приподнят на опорах
    turn_rad = math.radians(turn)
    axis_a = np.array([math.cos(turn_rad), math.sin(turn_rad)])
    axis_b = np.array([-axis_a[1], axis_a[0]])
    def local(a, b):
        return np.array([x, y]) + axis_a * a + axis_b * b
    # опоры: лапа, наклонная стойка, гидроцилиндр
    for index in range(4):
        angle = math.radians(45 + 90 * index)
        direction = axis_a * math.cos(angle) + axis_b * math.sin(angle)
        foot = np.array([x, y]) + direction * half * 1.0
        slab(mesh, STEEL_DARK, rounded_rect(foot[0], foot[1], 58, 58, turn + 45 + 90 * index, 12, 3), base_z, base_z + 12, 4)
        top = np.array([x, y]) + direction * half * 0.72
        props.cylinder(mesh, STEEL_DARK, (foot[0], foot[1], base_z + 10), (top[0], top[1], base_z + lift + 40), 13, 10)
        props.cylinder(mesh, STEEL, (foot[0] + direction[1] * 16, foot[1] - direction[0] * 16, base_z + 10),
                       (top[0] + direction[1] * 12, top[1] - direction[0] * 12, base_z + lift + 30), 5, 8)
    # нижний пояс: юбка наружу, пояс с окнами, пояс брони
    base_plan = rounded_poly(x, y, half * 0.80, 8, turn + 22.5, 0.2, 3 if detail else 2)
    wide = rounded_poly(x, y, half * 0.94, 8, turn + 22.5, 0.2, 3 if detail else 2)
    z0 = base_z + lift
    z_window = z0 + height * 0.22
    z_window_top = z_window + 14
    z_deck = z0 + height * 0.36
    levels = [(base_plan, z0), (wide, z0 + height * 0.12), (wide, z_window), (wide, z_window_top),
              (wide, z_deck - 6), (inset(wide, 6), z_deck)]
    stack(mesh, levels, [STEEL_DARK, STEEL, WINDOW, STEEL, STEEL])
    # полоса предупреждения по низу юбки
    hazard_ring = [(base_plan, z0 - 2), (scaled(base_plan, 1.02), z0 + 6)]
    stack(mesh, hazard_ring, [HAZARD], cap=False, cast=False)
    # бронеплиты на гранях корпуса
    if detail:
        for index in range(8):
            angle = math.radians(turn + 22.5 + 45 * index + 22.5)
            outward = np.array([math.cos(angle), math.sin(angle)])
            along = np.array([-outward[1], outward[0]])
            spot = np.array([x, y]) + outward * half * 0.93
            plate(mesh, STEEL if index % 2 else STEEL_DARK, (spot[0], spot[1], z0 + height * 0.30), along, outward,
                  half * 0.48, height * 0.14, 8, 18)
    # надстройка: смещена назад, передняя грань наклонная
    back = local(-half * 0.16, 0)
    upper = rounded_rect(back[0], back[1], half * 1.05, half * 1.25, turn, 22, 4 if detail else 2)
    upper_top = rounded_rect(back[0] - axis_a[0] * 10, back[1] - axis_a[1] * 10, half * 0.86, half * 1.12, turn, 18, 4 if detail else 2)
    z_upper = z_deck + height * 0.34
    tapered(mesh, STEEL, upper, upper_top, z_deck, z_upper, 6, STEEL_DARK)
    # окна надстройки: полоса спереди
    front = local(half * 0.36, 0)
    strip = rounded_rect(front[0], front[1], 10, half * 0.9, turn, 3, 2)
    slab(mesh, WINDOW, strip, z_deck + height * 0.14, z_deck + height * 0.20, 1.5, cast=False)
    # рубка
    cab_center = local(half * 0.05, half * 0.25)
    cab = rounded_rect(cab_center[0], cab_center[1], half * 0.42, half * 0.42, turn, 14, 3)
    z_cab = z_upper + height * 0.16
    stack(mesh, [(cab, z_upper), (cab, z_upper + height * 0.06), (scaled(cab, 1.06), z_upper + height * 0.06),
                 (scaled(cab, 1.06), z_upper + height * 0.12), (cab, z_upper + height * 0.12), (inset(cab, 5), z_cab)],
          [STEEL_DARK, STEEL_DARK, WINDOW, STEEL, STEEL])
    # антенна и тарелка
    mast_base = local(-half * 0.45, -half * 0.35)
    props.cylinder(mesh, STEEL_DARK, (mast_base[0], mast_base[1], z_upper), (mast_base[0], mast_base[1], base_z + height + 40), 4, 8)
    light_box(mesh, GLOW_RED, (mast_base[0], mast_base[1], base_z + height + 44), 7)
    LIGHTS.append((mast_base[0], mast_base[1], base_z + height + 50, 120, RED))
    if detail:
        dish = local(-half * 0.42, half * 0.42)
        props.cylinder(mesh, STEEL_DARK, (dish[0], dish[1], z_upper), (dish[0], dish[1], z_upper + 26), 6, 8)
        cap(mesh, STEEL, (dish[0], dish[1], z_upper + 40), (axis_a[0], axis_a[1], 1.4), 30, 10)
        # вентиляционные короба на крыше надстройки
        for offset in (-0.25, 0.1):
            vent = local(-half * 0.2, half * offset * 2)
            slab(mesh, STEEL_DARK, rounded_rect(vent[0], vent[1], 40, 28, turn, 6, 2), z_upper, z_upper + 16, 3)
    # огни по углам корпуса
    for index in range(4):
        angle = math.radians(turn + 45 * (2 * index + 1))
        spot = np.array([x, y]) + np.array([math.cos(angle), math.sin(angle)]) * half * 0.92
        light_box(mesh, GLOW_RED if index % 2 else GLOW_BLUE, (spot[0], spot[1], z_deck + 4), 6)
    for side in (-1, 1):
        spot = local(half * 0.97, side * half * 0.3)
        LIGHTS.append((spot[0], spot[1], z_window + 10, 140, WARM))
    return mesh


def hangar(x, y, base_z, length, width, height, turn, detail=True):
    """ангар: корпус, двускатная крыша, ворота в торце (+ось), контрфорсы, вентиляция."""
    mesh = props.Mesh()
    turn_rad = math.radians(turn)
    axis_a = np.array([math.cos(turn_rad), math.sin(turn_rad)])
    axis_b = np.array([-axis_a[1], axis_a[0]])
    def local(a, b):
        return np.array([x, y]) + axis_a * a + axis_b * b
    body = rounded_rect(x, y, length, width, turn, 16, 3 if detail else 2)
    z_wall = base_z + height * 0.62
    roof = rounded_rect(x, y, length * 0.98, width * 0.34, turn, 10, 3 if detail else 2)
    stack(mesh, [(scaled(body, 1.02), base_z), (body, base_z + 10), (body, z_wall - 18), (body, z_wall - 8),
                 (body, z_wall), (roof, base_z + height)],
          [STEEL_DARK, STEEL, WINDOW, STEEL, STEEL_DARK])
    # ворота в торце
    door = local(length / 2 + 2, 0)
    frame = rounded_rect(door[0], door[1], 10, width * 0.62, turn, 3, 2)
    slab(mesh, HAZARD, frame, base_z, base_z + height * 0.5, 2, cast=False)
    leaf = rounded_rect(door[0] + axis_a[0] * 4, door[1] + axis_a[1] * 4, 8, width * 0.54, turn, 2, 2)
    slab(mesh, STEEL_DARK, leaf, base_z, base_z + height * 0.45, 2, cast=False)
    LIGHTS.append((door[0] + axis_a[0] * 30, door[1] + axis_a[1] * 30, base_z + height * 0.55, 160, WARM))
    light_box(mesh, GLOW_BLUE, (door[0] + axis_a[0] * 6, door[1] + axis_a[1] * 6, base_z + height * 0.53), 6)
    if detail:
        # контрфорсы по длинным сторонам
        for side in (-1, 1):
            for along in (-0.32, 0.0, 0.32):
                spot = local(length * along, side * width / 2)
                plan_bottom = rounded_rect(spot[0] + axis_b[0] * side * 12, spot[1] + axis_b[1] * side * 12, 26, 30, turn, 6, 2)
                plan_top = rounded_rect(spot[0], spot[1], 22, 8, turn, 3, 2)
                tapered(mesh, STEEL_DARK, plan_bottom, plan_top, base_z, z_wall - 10, 3)
        # вентиляция на крыше
        for along in (-0.3, 0.05, 0.35):
            spot = local(length * along, 0)
            props.cylinder(mesh, STEEL_DARK, (spot[0], spot[1], base_z + height - 6), (spot[0], spot[1], base_z + height + 18), 12, 10)
            cap(mesh, STEEL, (spot[0], spot[1], base_z + height + 18), (0, 0, 1), 15, 6)
    return mesh


def depot(x, y, base_z, size, turn, detail=True):
    """склад-коробка (72): наклонные борта, верхняя плита с полосами по краю, угловые стойки."""
    mesh = props.Mesh()
    height = 72
    bottom = rounded_rect(x, y, size, size, turn, 12, 3 if detail else 2)
    top = rounded_rect(x, y, size * 0.82, size * 0.82, turn, 10, 3 if detail else 2)
    tapered(mesh, STEEL, bottom, top, base_z, base_z + height - 12, 4, STEEL_DARK)
    lid = rounded_rect(x, y, size * 0.86, size * 0.86, turn, 10, 3 if detail else 2)
    stack(mesh, [(lid, base_z + height - 14), (lid, base_z + height - 6), (inset(lid, 3), base_z + height)],
          [HAZARD, STEEL_DARK])
    if detail:
        turn_rad = math.radians(turn)
        axis_a = np.array([math.cos(turn_rad), math.sin(turn_rad)])
        axis_b = np.array([-axis_a[1], axis_a[0]])
        for sa, sb in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
            spot = np.array([x, y]) + axis_a * sa * size * 0.44 + axis_b * sb * size * 0.44
            slab(mesh, STEEL_DARK, rounded_rect(spot[0], spot[1], 18, 18, turn, 5, 2), base_z, base_z + height - 18, 3)
        light_box(mesh, GLOW_BLUE, (x, y, base_z + height + 2), 8)
    return mesh


def bunker(x, y, base_z, length, width, turn, detail=True):
    """бункер (96): скруглённый корпус, бойница по кругу, люк сверху."""
    mesh = props.Mesh()
    height = 96
    corner = width * 0.38
    bottom = rounded_rect(x, y, length, width, turn, corner, 4 if detail else 2)
    middle = rounded_rect(x, y, length * 0.96, width * 0.92, turn, corner * 0.9, 4 if detail else 2)
    top = rounded_rect(x, y, length * 0.84, width * 0.74, turn, corner * 0.8, 4 if detail else 2)
    stack(mesh, [(scaled(bottom, 1.03), base_z), (bottom, base_z + 12), (middle, base_z + height * 0.56),
                 (middle, base_z + height * 0.68), (top, base_z + height - 6), (inset(top, 6), base_z + height)],
          [STEEL_DARK, STEEL, SLIT, STEEL, STEEL_DARK])
    if detail:
        slab(mesh, STEEL_DARK, rounded_rect(x, y, 34, 34, turn, 14, 3), base_z + height - 2, base_z + height + 8, 3)
    LIGHTS.append((x, y, base_z + height * 0.62, 70, WARM))
    return mesh


def turret(x, y, base_z, turn, detail=True):
    """ракетная башня: восьмигранное основание, колонна, голова с двумя блоками ракет."""
    mesh = props.Mesh()
    slab(mesh, STEEL_DARK, rounded_poly(x, y, 46, 8, 22.5, 0.2, 2), base_z, base_z + 28, 5)
    tapered(mesh, STEEL, rounded_poly(x, y, 30, 8, 22.5, 0.2, 2), rounded_poly(x, y, 20, 8, 22.5, 0.2, 2),
            base_z + 28, base_z + 150, 3)
    head_z = base_z + 150
    turn_rad = math.radians(turn)
    axis_a = np.array([math.cos(turn_rad), math.sin(turn_rad)])
    axis_b = np.array([-axis_a[1], axis_a[0]])
    head = rounded_rect(x, y, 56, 46, turn, 14, 3)
    stack(mesh, [(head, head_z), (scaled(head, 1.08), head_z + 16), (scaled(head, 1.08), head_z + 30), (inset(head, 8), head_z + 40)],
          [STEEL_DARK, STEEL, STEEL])
    for side in (-1, 1):
        pod = np.array([x, y]) + axis_b * side * 40
        pod_plan = rounded_rect(pod[0], pod[1], 52, 26, turn, 6, 2)
        slab(mesh, STEEL, pod_plan, head_z + 8, head_z + 44, 4, HAZARD)
        if detail:
            for row in (0, 1):
                for column in (-1, 1):
                    mouth = pod + axis_a * 27 + axis_b * column * 6
                    z = head_z + 18 + row * 14
                    props.cylinder(mesh, SLIT, (mouth[0] - axis_a[0] * 3, mouth[1] - axis_a[1] * 3, z), (mouth[0], mouth[1], z), 4.5, 8)
    light_box(mesh, GLOW_RED, (x, y, head_z + 46), 6)
    LIGHTS.append((x, y, head_z + 56, 90, RED))
    return mesh


def tank(x, y, base_z, radius, height, detail=True):
    """цистерна: цоколь, корпус с кольцами, купол, лестница, трубы."""
    mesh = props.Mesh()
    sides = 20 if detail else 12
    profile = [(radius * 1.08, 0), (radius * 1.08, 10), (radius, 12), (radius, height * 0.86)]
    dome = [(radius * math.cos(angle), height * 0.86 + radius * 0.34 * math.sin(angle))
            for angle in np.linspace(0.15, math.pi / 2, 6)]
    profile += [(max(point[0], 0.01), point[1]) for point in dome]
    props.lathe(mesh, RUST, (x, y, base_z), profile[::-1], sides, cap_top=False)
    props.caster([(x + radius * math.cos(a), y + radius * math.sin(a), z) for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)
                  for z in (base_z, base_z + height)])
    if detail:
        for level in (0.3, 0.6):
            band = [(radius + 3, height * level + 4), (radius + 3, height * level - 4)]
            props.lathe(mesh, STEEL_DARK, (x, y, base_z), band, sides, cast=False)
        props.ladder(mesh, (x + radius + 6, y, base_z), base_z + height * 0.9, (1, 0, 0), 12, STEEL_DARK)
        pipe_start = (x - radius * 0.7, y - radius * 0.7, base_z + height * 0.2)
        props.cylinder(mesh, STEEL_DARK, pipe_start, (x - radius * 1.5, y - radius * 1.5, base_z + height * 0.2), 6, 8)
        props.cylinder(mesh, STEEL_DARK, (x - radius * 1.5, y - radius * 1.5, base_z + height * 0.2),
                       (x - radius * 1.5, y - radius * 1.5, base_z), 6, 8)
    light_box(mesh, GLOW_RED, (x, y, base_z + height * 0.86 + radius * 0.34 + 4), 5)
    return mesh


def barricade(start, end, base_z, detail=True):
    """броневой щит (64): плита наклонена назад, два подкоса, полоса по верху."""
    mesh = props.Mesh()
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    along = end - start
    length = np.linalg.norm(along)
    along /= length
    outward = np.array([-along[1], along[0]])
    middle = (start + end) / 2
    plate(mesh, STEEL, (middle[0], middle[1], base_z + 32), along, outward, length, 66, 12, 10)
    plate(mesh, HAZARD, (middle[0] + outward[0] * 6, middle[1] + outward[1] * 6, base_z + 60), along, outward, length * 0.96, 8, 4, 10, cast=False)
    if detail:
        for t in (0.22, 0.78):
            spot = start + (end - start) * t
            foot = spot - outward * 34
            props.cylinder(mesh, STEEL_DARK, (spot[0], spot[1], base_z + 44), (foot[0], foot[1], base_z), 4, 8)
            slab(mesh, STEEL_DARK, rounded_rect(foot[0], foot[1], 16, 16, 0, 4, 2), base_z, base_z + 6, 2, cast=False)
    return mesh


def mast(x, y, base_z, height, detail=True):
    """решётчатая мачта с прожектором и красным огнём."""
    mesh = props.Mesh()
    slab(mesh, STEEL_DARK, rounded_rect(x, y, 56, 56, 0, 10, 2), base_z, base_z + 10, 3)
    props.lattice_mast(mesh, (x, y), base_z + 10, base_z + height, 22, 9, STEEL_DARK)
    top = base_z + height
    slab(mesh, STEEL, rounded_rect(x, y, 34, 34, 0, 8, 2), top, top + 8, 2)
    light_box(mesh, GLOW_RED, (x, y, top + 14), 6)
    LIGHTS.append((x, y, top - 20, 260, WARM))
    LIGHTS.append((x, y, top + 20, 80, RED))
    return mesh


def blastwall(start, end, base_z, detail=True):
    """отбойная стена (120): толщина 24, контрфорсы с обратной стороны, полоса и лампы."""
    mesh = props.Mesh()
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    along = end - start
    length = np.linalg.norm(along)
    direction = along / length
    turn = math.degrees(math.atan2(direction[1], direction[0]))
    middle = (start + end) / 2
    body = rounded_rect(middle[0], middle[1], length, 24, turn, 11, 4 if detail else 2)
    stack(mesh, [(scaled(body, 1.0, 1.25), base_z), (body, base_z + 14), (body, base_z + 96), (body, base_z + 106),
                 (inset(body, 5), base_z + 120)], [STEEL_DARK, STEEL, HAZARD, STEEL_DARK])
    normal = np.array([-direction[1], direction[0]])
    if detail:
        count = max(2, int(length // 160))
        for index in range(count + 1):
            spot = start + along * (0.04 + 0.92 * index / count)
            for side in (-1, 1):
                foot = spot + normal * side * 30
                plan_bottom = rounded_rect(foot[0], foot[1], 22, 40, turn, 6, 2)
                plan_top = rounded_rect(spot[0] + normal[0] * side * 12, spot[1] + normal[1] * side * 12, 18, 6, turn, 2, 2)
                tapered(mesh, STEEL_DARK, plan_bottom, plan_top, base_z, base_z + 80, 3)
            light_box(mesh, WINDOW, (spot[0] + normal[0] * 13, spot[1] + normal[1] * 13, base_z + 88), 6)
    return mesh


# ================================================================ текстуры

def _soft(edge0, edge1, value):
    t = np.clip((value - edge0) / (edge1 - edge0), 0, 1)
    return t * t * (3 - 2 * t)


def _relief(height, strength, ao_radius=6, ao_strength=1.0):
    grad_y, grad_x = np.gradient(height)
    light = np.clip(1 - (grad_x + grad_y) * strength, 0.45, 1.6)
    hollow = np.clip(ndimage.gaussian_filter(height, ao_radius, mode='wrap') - height, 0, None)
    return light * np.clip(1 - hollow * ao_strength, 0.35, 1)


def _scratches(size, count, seed, length=(8, 48)):
    local = np.random.default_rng(seed)
    field = np.zeros((size, size))
    for _ in range(count):
        x0, y0 = local.integers(0, size, 2)
        angle = local.uniform(0, math.pi)
        steps = local.integers(*length)
        for step in range(steps):
            field[int(y0 + step * math.sin(angle)) % size, int(x0 + step * math.cos(angle)) % size] = 1
    return np.clip(ndimage.gaussian_filter(field, 0.5, mode='wrap') * 2, 0, 1)


def _image(color):
    return Image.fromarray(np.clip(color, 0, 255).astype(np.uint8))


def tex_deck(seed, base=(118, 122, 128), size=1024):
    """палуба: плиты 256 (иногда сдвоенные), швы с фаской, болты, рифлёные и решётчатые плиты,
    стёртая краска, царапины, масляные пятна, полосы от шагов."""
    local = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size]
    plate = 256
    cells = size // plate
    # раскладка: часть вертикальных швов пропущена (сдвоенные плиты)
    seams = (yy % plate == 0) | (xx % plate == 0)
    ids = (yy // plate) * cells + (xx // plate)
    for row in range(cells):
        for col in range(cells):
            if local.random() < 0.3:
                band = (yy // plate == row) & (xx == ((col + 1) * plate) % size) & (yy % plate != 0)
                seams[band] = False
                ids[(yy // plate == row) & (xx // plate == (col + 1) % cells)] = row * cells + col
    tiled = np.tile(seams, (3, 3))
    edge = ndimage.distance_transform_edt(~tiled)[size:2 * size, size:2 * size]
    edge_x = edge
    height = _soft(1, 7, edge).astype(float)
    # болты по краям плит
    bolts = np.zeros((size, size))
    for row in range(cells):
        for col in range(cells):
            for offset in range(20, plate, 59):
                for bx, by in ((col * plate + offset + 10, row * plate + 11), (col * plate + 11, row * plate + offset + 10)):
                    bolts[by % size, bx % size] = 1
    bolts = np.clip(ndimage.gaussian_filter(bolts, 2.4, mode='wrap') * 50, 0, 1)
    bolts *= (edge > 6)
    height += 0.5 * bolts
    kind = local.random(cells * cells)
    tread = np.zeros((size, size), dtype=bool)
    grate = np.zeros((size, size), dtype=bool)
    for index in range(cells * cells):
        mask = ids == index
        if kind[index] < 0.18:
            tread |= mask
        elif kind[index] < 0.23:
            grate |= mask
    # рифление: ромбы под 45°
    diamond = (np.abs(((xx + yy) % 24) - 12) < 3) & (np.abs(((xx - yy) % 48) - 24) < 9)
    height += 0.35 * (tread & diamond & (edge > 10))
    holes = ((xx % 20) > 5) & ((yy % 20) > 5) & (edge > 12)
    height -= 0.9 * (grate & holes)
    # цвет: краска плит с разбросом, стёртые места, царапины, пятна
    plate_tone = 0.9 + 0.16 * local.random(cells * cells)
    paint = np.array(base, float) * plate_tone[ids][..., None]
    large = isl_noise(size, 1.6, seed + 1)
    grain = isl_noise(size, 0.6, seed + 2)
    paint *= (0.92 + 0.12 * large)[..., None] * (0.96 + 0.07 * grain)[..., None]
    wear = _soft(0.6, 0.8, isl_noise(size, 1.1, seed + 3) + 0.25 * _soft(12, 2, edge))
    bare = np.array([162, 164, 162]) * (0.9 + 0.2 * grain)[..., None]
    color = paint * (1 - wear[..., None] * 0.7) + bare * wear[..., None] * 0.7
    color += 36 * _scratches(size, 120, seed + 4)[..., None]
    # полосы от шагов: вытянутые тёмные следы вдоль y
    steps = ndimage.gaussian_filter(local.normal(0, 1, (size, size)), (40, 3), mode='wrap')
    steps = _soft(0.6, 1.4, steps / steps.std())
    color *= (1 - 0.18 * steps)[..., None]
    oil = _soft(0.78, 0.92, isl_noise(size, 1.5, seed + 5))
    color = color * (1 - 0.45 * oil[..., None]) + np.array([30, 28, 26]) * 0.45 * oil[..., None]
    rust = _soft(0.82, 0.95, isl_noise(size, 1.2, seed + 6)) * _soft(10, 0, edge)
    color = color * (1 - 0.6 * rust[..., None]) + np.array([118, 64, 34]) * 0.6 * rust[..., None]
    color *= _relief(height * 24, 1.0, 4, 2.0)[..., None]
    color[grate & holes] *= 0.3
    return _image(color)


def tex_bulkhead(seed, size=512):
    """стенки верхних палуб (128 = 256 точек): рёбра через 64, пояса по краям палубы,
    копоть снизу; повтор по вертикали 256 точек — пояса совпадают с краем палубы."""
    yy, xx = np.mgrid[0:size, 0:size]
    rib = np.minimum(xx % 128, 128 - xx % 128)
    height = 0.6 * _soft(10, 4, rib)
    band = (yy - 208) % 256
    band_distance = np.minimum(band, 256 - band)
    height += 0.5 * _soft(18, 12, band_distance)
    panel = np.minimum((yy - 80) % 256, 256 - (yy - 80) % 256)
    height -= 0.25 * _soft(2, 0, panel)
    base = np.array([86, 92, 100], float)
    color = base * (0.9 + 0.14 * isl_noise(size, 1.5, seed))[..., None]
    soot = _soft(0.5, 1.0, isl_noise(size, 1.3, seed + 1)) * 0.25
    color *= (1 - soot)[..., None]
    streak = ndimage.gaussian_filter(np.random.default_rng(seed).normal(0, 1, (size, size)), (30, 1.5), mode='wrap')
    color *= (1 - 0.15 * _soft(0.5, 1.5, streak / streak.std()))[..., None]
    stripe = (band_distance < 10) & (((xx + yy) // 24) % 2 == 0)
    color[stripe] = color[stripe] * 0.4 + np.array([196, 156, 40]) * 0.6
    color += 40 * _scratches(size, 80, seed + 2)[..., None]
    color *= _relief(height * 26, 1.0, 4, 1.5)[..., None]
    return _image(color)


def tex_steel(seed, base, size=512):
    """крашеная сталь построек: листы с утопленными швами, заклёпки, стёртая краска на швах,
    потёки и копоть, царапины."""
    local = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size]
    cols = np.array([0, 160, 352, 512])
    rows = np.array([0, 128, 300, 512])
    col_index = np.searchsorted(cols, xx, side='right') - 1
    row_index = np.searchsorted(rows, yy, side='right') - 1
    edge_x = np.minimum(xx - cols[col_index], cols[col_index + 1] - xx)
    edge_y = np.minimum(yy - rows[row_index], rows[row_index + 1] - yy)
    edge = np.minimum(edge_x, edge_y)
    height = _soft(1, 5, edge).astype(float)
    rivets = np.zeros((size, size))
    rivets[(edge_y == 9) & (xx % 42 == 21)] = 1
    rivets[(edge_x == 9) & (yy % 42 == 21)] = 1
    height += 0.35 * np.clip(ndimage.gaussian_filter(rivets, 1.3, mode='wrap') * 18, 0, 1)
    tone = 0.92 + 0.12 * local.random(16)
    paint = np.array(base, float) * tone[(row_index * 4 + col_index) % 16][..., None]
    grain = isl_noise(size, 0.6, seed + 1)
    paint *= (0.93 + 0.12 * isl_noise(size, 1.7, seed + 2))[..., None] * (0.96 + 0.06 * grain)[..., None]
    wear = _soft(0.66, 0.84, isl_noise(size, 1.1, seed + 3) + 0.15 * _soft(10, 2, edge))
    bare = np.array([150, 152, 150]) * (0.9 + 0.2 * grain)[..., None]
    color = paint * (1 - wear[..., None] * 0.8) + bare * wear[..., None] * 0.8
    color += 26 * _scratches(size, 50, seed + 4)[..., None]
    streak = ndimage.gaussian_filter(local.normal(0, 1, (size, size)), (34, 2), mode='wrap')
    color *= (1 - 0.2 * _soft(0.4, 1.6, streak / streak.std()))[..., None]
    soot = _soft(0.55, 1.0, isl_noise(size, 1.4, seed + 5)) * 0.22
    color *= (1 - soot)[..., None]
    color *= _relief(height * 24, 1.0, 4, 1.8)[..., None]
    return _image(color)


def tex_window(size=256):
    """окна: тёмные рамы, тёплые стёкла, часть темнее."""
    local = np.random.default_rng(71)
    yy, xx = np.mgrid[0:size, 0:size]
    pane_x, pane_y = xx % 32, yy % 64
    frame = (pane_x < 4) | (pane_y < 5) | (pane_y > 58)
    index = (yy // 64) * (size // 32) + xx // 32
    brightness = np.where(local.random(index.max() + 1) < 0.25, 0.45, 1.0)[index]
    glass = np.array([255, 196, 116], float) * brightness[..., None]
    glass *= (0.85 + 0.15 * (1 - pane_y / 64))[..., None]
    color = np.where(frame[..., None], np.array([40, 42, 46], float), glass)
    return _image(color)


def tex_slit(size=128):
    """бойница: тёмная щель с тусклым тёплым светом изнутри."""
    yy, xx = np.mgrid[0:size, 0:size]
    middle = np.abs(yy - size / 2) / (size / 2)
    color = np.array([14, 14, 16], float) + np.array([120, 70, 30]) * np.clip(1 - middle * 1.6, 0, 1)[..., None] * 0.5
    posts = (xx % 64) < 6
    color[posts] = (44, 46, 50)
    return _image(color)


def tex_glow(color, size=64):
    yy, xx = np.mgrid[0:size, 0:size]
    radius = np.hypot(xx - size / 2, yy - size / 2) / (size / 2)
    value = np.array(color, float) * (0.8 + 0.2 * np.clip(1 - radius, 0, 1))[..., None]
    return _image(value)


def tex_pad(letter, font_path, seed):
    """площадка маяка: стальной круг посадочной площадки, голубое кольцо, буква, полосы."""
    size = 256
    base = np.array(tex_steel(seed, (84, 92, 104), size)).astype(float)
    yy, xx = np.mgrid[0:size, 0:size]
    radius = np.hypot(xx - 128, yy - 128)
    angle = np.degrees(np.arctan2(yy - 128, xx - 128))
    chevron = (radius > 96) & (radius < 112) & (((angle + 180) // 15) % 2 == 0)
    base[chevron] = base[chevron] * 0.3 + np.array([200, 160, 40]) * 0.7
    image = _image(base)
    draw = ImageDraw.Draw(image)
    draw.ellipse((12, 12, 244, 244), outline=(80, 210, 255), width=10)
    draw.ellipse((36, 36, 220, 220), outline=(140, 230, 255), width=3)
    font = ImageFont.truetype(font_path, 130)
    draw.text((128, 132), letter, font=font, fill=(226, 230, 236), anchor='mm')
    return image


def isl_noise(size, beta, seed):
    return sp._noise(size, beta, seed)
