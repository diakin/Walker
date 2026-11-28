"""Походка K7 с длинным шагом (WALKER, 29.11.2026).

python3 walker/tools/k7_gait.py <lower.glb> [out.glb]

Исходные анимации ног K7 шагали коротко: ступня в опоре проходила 1.04 единицы модели за
шаг в беге и 0.67 в заднем ходе (1 единица = 14 единиц Quake), поэтому при скорости 55.6 ед./с
робот делал 3.8 шага в секунду вперёд и 5.9 назад. Скрипт строит ходьбу заново по обратной
кинематике ноги (бедро и голень по 0.95, ступня всегда параллельна земле в опоре):

  - шаг STRIDE = 1.637 единицы модели (22.9 единицы Quake, 4.6 м): 2.4 шага в секунду при
    55.6 ед./с, вперёд и назад одинаково;
  - опора - половина цикла (DUTY 0.5): одна нога всегда на земле, звук шага на кадре 0 и в
    середине цикла, как ждёт cg_players.c;
  - в опоре ступня идёт с постоянной скоростью, по высоте земли (подошва -1.689): не скользит,
    если fps из animation.cfg даёт ей 110 ед./с при темпе ног 1 (cg_strideSpeed 110):
    fps = 110 * DUTY * кадры / (14 * STRIDE) - LEGS_RUN 24, LEGS_WALK, LEGS_BACK и
    LEGS_WALKCR 36;
  - перенос: ступня поднимается на LIFT по синусу и слегка задирает носок;
  - таз выше всего, когда ноги на краях шага, и проседает на PELVIS_DIP к середине опоры;
    высота выбрана так, что на краю шага колено согнуто не меньше чем на 43 градуса: при
    более прямой ноге расстояние между пальцами цилиндра колена (k7_knee_actuator.py)
    больше 1.05 и шток выходит из корпуса (таз 2.027 - колено 31 градус - не подходит);
  - лёгкий крен таза в сторону опорной ноги.

Меняются только ключи таза, бёдер, колен и голеностопов в LEGS_RUN, LEGS_WALK, LEGS_BACK и
LEGS_WALKCR (число и время ключей прежние). Скрипт работает на модели до
k7_knee_actuator.py: тот подбирает шток колена по новым углам.
"""
import sys, math
import numpy as np
import k7_hydraulics as glb

THIGH = SHIN = 0.95
ROOT_Y = -1.71                  # lower_root
ANKLE_GROUND = -1.319           # голеностоп, когда подошва на земле (-1.689)
STRIDE = 1.637
DUTY = 0.5
PELVIS_TOP = 1.960              # таз на краях шага (узел pelvis; выше - шток колена K7 выходит из корпуса)
PELVIS_DIP = 0.08
CROUCH = 0.25                   # LEGS_WALKCR: таз ниже
LIFT = 0.28
TOE_UP = math.radians(12)
ROLL = math.radians(2.4)
GAITS = {                       # анимация: направление (+1 вперёд, -1 назад), присед
    'LEGS_RUN': (1, False),
    'LEGS_WALK': (1, False),
    'LEGS_BACK': (-1, False),
    'LEGS_WALKCR': (1, True),
}


def quat_x(angle):
    return [math.sin(angle / 2), 0.0, 0.0, math.cos(angle / 2)]


def quat_z(angle):
    return [0.0, 0.0, math.sin(angle / 2), math.cos(angle / 2)]


def foot_target(phase, direction):
    """ступня (голеностоп) относительно бедра по z и по высоте, фаза 0..1 от постановки"""
    half = STRIDE / 2
    if phase < DUTY:
        share = phase / DUTY
        along = half - STRIDE * share
        height, pitch = ANKLE_GROUND, 0.0
    else:
        share = (phase - DUTY) / (1 - DUTY)
        along = -half + STRIDE * (0.5 - 0.5 * math.cos(math.pi * share))
        height = ANKLE_GROUND + LIFT * math.sin(math.pi * share)
        pitch = -TOE_UP * math.sin(math.pi * share)
    return along * direction, height, pitch


def leg_angles(hip_y, ankle_z, ankle_y, foot_pitch):
    """углы бедра, колена и голеностопа (вокруг x; колено вперёд), ступня под углом foot_pitch"""
    delta_y, delta_z = ankle_y - hip_y, ankle_z
    distance = math.hypot(delta_y, delta_z)
    if distance > THIGH + SHIN - 1e-4:
        raise SystemExit(f'leg can not reach: {distance:.3f}')
    direction = math.atan2(-delta_z, -delta_y)          # отрезок с углом a идёт в (-cos a, -sin a)
    half = math.acos(distance / (THIGH + SHIN))
    thigh = direction - half
    shin = direction + half
    return thigh, shin - thigh, foot_pitch - shin, math.degrees(2 * half)


def main():
    source = sys.argv[1]
    target = sys.argv[2] if len(sys.argv) > 2 else source
    document, binary = glb.read_glb(source)
    names = [node.get('name', '') for node in document['nodes']]
    joints = {name: names.index(name) for name in ('pelvis', 'hip_L', 'hip_R', 'knee_L', 'knee_R', 'ankle_L', 'ankle_R')}
    for animation in document['animations']:
        if animation['name'] not in GAITS:
            continue
        direction, crouch = GAITS[animation['name']]
        channels = {(channel['target']['node'], channel['target']['path']): channel for channel in animation['channels']}
        times = glb.accessor(document, binary, animation['samplers'][channels[(joints['hip_L'], 'rotation')]['sampler']]['input'])
        frames = len(times)
        keys = {key: [] for key in channels}
        bends = []
        for frame in range(frames):
            phase = frame / frames
            pelvis_y = PELVIS_TOP - PELVIS_DIP * math.sin(2 * math.pi * phase) ** 2 - (CROUCH if crouch else 0)
            roll = ROLL * math.sin(2 * math.pi * phase)
            keys[(joints['pelvis'], 'translation')].append([0.0, pelvis_y, 0.0])
            keys[(joints['pelvis'], 'rotation')].append(quat_z(roll))
            for side, offset in (('L', 0.0), ('R', 0.5)):
                # крен поднимает и опускает бедро (оно на x = ±0.98 от середины таза)
                hip_x = document['nodes'][joints['hip_' + side]]['translation'][0]
                hip_y = ROOT_Y + pelvis_y + hip_x * math.sin(roll)
                along, height, pitch = foot_target((phase + offset) % 1.0, direction)
                hip, knee, ankle, bend = leg_angles(hip_y, along, height, pitch)
                bends.append(bend)
                keys[(joints['hip_' + side], 'rotation')].append(quat_x(hip))
                keys[(joints['knee_' + side], 'rotation')].append(quat_x(knee))
                keys[(joints['ankle_' + side], 'rotation')].append(quat_x(ankle))
        for key, values in keys.items():
            if not values:
                continue
            channel = channels.get(key)
            if channel is None:
                raise SystemExit(f'{animation["name"]}: no channel {names[key[0]]} {key[1]}')
            sampler = animation['samplers'][channel['sampler']]
            kind = 'VEC4' if key[1] == 'rotation' else 'VEC3'
            sampler['output'] = glb.add_accessor(document, binary, np.array(values, np.float32), kind)
            sampler['interpolation'] = 'LINEAR'
        print(f'{animation["name"]}: {frames} keys, knee bend {min(bends):.0f}..{max(bends):.0f} degrees')
    glb.write_glb(target, document, binary)


if __name__ == '__main__':
    main()
