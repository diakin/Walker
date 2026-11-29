"""Три варианта выстрела танковой пушки для TARAN (29.11.2026), на выбор.

python3 walker/tools/taran_variants.py <папка вывода>

Пишет tank_a_dry.wav, tank_b_heavy.wav, tank_c_whip.wav, tank_d_sample.wav (22050 Гц, 16 бит, моно).
В игру не ставит: выбранный вариант переносится в make_sounds.py (heavy_cannon_shot).

Из чего складывается выстрел танковой пушки (как его собирают для кино):
  - дульная ударная волна: N-волна - мгновенный скачок давления и спад через ноль за
    несколько миллисекунд; она даёт резкий широкополосный хлопок;
  - толчок давления: один-два периода 25-45 Гц, его чувствуют грудью;
  - тело взрыва пороховых газов: шум 60-600 Гц, гаснет за 0,1-0,3 с;
  - раскат: низкий шум ниже 150 Гц с неровной громкостью, гаснет медленно.
Металла (откат, затвор) и эха нет - их просили убрать раньше. Варианты:
  A - близко и сухо: хлопок, толчок 35 Гц, короткое тело; 0,7 с;
  B - тяжёлый с раскатом: хлопок мягче, толчок 28 Гц, длинный неровный низкий раскат; 1,6 с;
      затем раскат короткий и ровный (без отзвуков), добавлены высокие: хлопок 1,5-9 кГц и
      шипение 2-9 кГц; 1,0 с;
  C - хлёсткий: двойной хлопок (сверхзвуковой снаряд и дульная волна через 12 мс), больше
      средних частот, толчок 40 Гц; 0,6 с. По просьбе толчок втрое дольше (спад 0,27 с
      вместо 0,09), звук 0,9 с. Затем толчок ниже - 40 -> 27 Гц (было 65 -> 40), и шипение
      газов: шум 2-9 кГц, гаснет за ~0,12 с.
"""
import os, sys, wave
import numpy as np
from scipy import signal

RATE = 22050


def time(seconds):
    return np.arange(int(seconds * RATE)) / RATE


def band(samples, low, high, order=2):
    nyquist = RATE / 2
    if low <= 0:
        sos = signal.butter(order, high / nyquist, 'low', output='sos')
    elif high >= nyquist:
        sos = signal.butter(order, low / nyquist, 'high', output='sos')
    else:
        sos = signal.butter(order, [low / nyquist, high / nyquist], 'band', output='sos')
    return signal.sosfilt(sos, samples)


def unit(samples):
    return samples / (np.max(np.abs(samples)) or 1)


def save(folder, name, samples, gain=0.95):
    data = (unit(samples) * gain * 32767).astype(np.int16)
    os.makedirs(folder, exist_ok=True)
    with wave.open(os.path.join(folder, name), 'wb') as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(data.tobytes())


def n_wave(seconds, start, length):
    """скачок давления в момент start и линейный спад до -1 за length секунд"""
    t = time(seconds) - start
    wave_shape = np.where((t >= 0) & (t < length), 1 - 2 * t / length, 0.0)
    return band(wave_shape, 0, 8000, 2)


def decay(t, time_constant):
    return np.exp(-np.maximum(t, 0) / time_constant)


def attack(t, seconds):
    return np.clip(t / seconds, 0, 1)


def pressure_punch(t, base, sweep, hit, drive):
    """толчок давления: тон base + sweep -> base Гц, спад hit, с перегрузом"""
    phase = 2 * np.pi * np.cumsum(base + sweep * np.exp(-t * 30)) / RATE
    tone = np.sin(phase) * attack(t, 0.001) * decay(t, hit)
    return np.tanh(tone * drive) / np.tanh(drive)


def rolling(generator, t, time_constant, rate_hz):
    """неровная громкость раската: медленный шум 0.6..1.4"""
    wobble = band(generator.normal(0, 1, len(t)), 0, rate_hz, 2)
    wobble = 1 + 0.4 * unit(wobble)
    return wobble * decay(t, time_constant)


def variant_a(generator):
    seconds = 0.7
    t = time(seconds)
    blast = n_wave(seconds, 0.0, 0.004)
    crack = band(generator.normal(0, 1, len(t)), 900, 8000, 2) * attack(t, 0.0002) * decay(t, 0.008)
    punch = pressure_punch(t, 35, 20, 0.12, 3.0)
    body = band(generator.normal(0, 1, len(t)), 60, 600, 4) * attack(t, 0.001) * decay(t, 0.09)
    shot = unit(blast) * 0.9 + unit(crack) * 0.8 + unit(punch) * 1.0 + unit(body) * 0.7
    return shot * np.clip((seconds - t) / 0.15, 0, 1)


def variant_b(generator):
    # 29.11.2026: раскат без «реверберации» - короткий и ровный (спад 0,2 с вместо 0,9 и без
    # неровной громкости, которая звучала как отзвуки), добавлены высокие: хлопок 1,5-9 кГц и
    # шипение газов 2-9 кГц; звук 1,0 с вместо 1,6
    seconds = 1.0
    t = time(seconds)
    blast = band(n_wave(seconds, 0.0, 0.006), 0, 3500, 2)
    crack = band(generator.normal(0, 1, len(t)), 600, 4000, 2) * attack(t, 0.0004) * decay(t, 0.012)
    punch = pressure_punch(t, 28, 22, 0.18, 3.5)
    body = band(generator.normal(0, 1, len(t)), 50, 450, 4) * attack(t, 0.002) * decay(t, 0.16)
    rumble = band(generator.normal(0, 1, len(t)), 20, 150, 4) * attack(t, 0.01) * decay(t, 0.2)
    bright = band(generator.normal(0, 1, len(t)), 1500, 9000, 2) * attack(t, 0.0002) * decay(t, 0.01)
    hiss = band(generator.normal(0, 1, len(t)), 2000, 9000, 2) * attack(t, 0.001) * decay(t, 0.12)
    shot = (unit(blast) * 0.6 + unit(crack) * 0.5 + unit(punch) * 1.0 + unit(body) * 0.8 + unit(rumble) * 0.6
        + unit(bright) * 0.6 + unit(hiss) * 0.35)
    return shot * np.clip((seconds - t) / 0.2, 0, 1)


def variant_c(generator):
    seconds = 0.9                                           # 29.11.2026: толчок втрое дольше, было 0,6
    t = time(seconds)
    projectile = n_wave(seconds, 0.0, 0.002)                # сверхзвуковой снаряд: короткий щелчок
    blast = n_wave(seconds, 0.012, 0.005)                    # дульная волна через 12 мс
    crack = band(generator.normal(0, 1, len(t)), 1200, 9000, 2) * attack(t - 0.012, 0.0002) * decay(t - 0.012, 0.01) * (t >= 0.012)
    mids = band(generator.normal(0, 1, len(t)), 300, 1500, 2) * attack(t - 0.012, 0.0005) * decay(t - 0.012, 0.03) * (t >= 0.012)
    punch = pressure_punch(np.maximum(t - 0.012, 0), 27, 13, 0.27, 3.0) * (t >= 0.012)	# 40 -> 27 Гц (было 65 -> 40), спад 0,27 с
    # шипение газов: высокочастотный шум 2-9 кГц, гаснет за ~0,12 с (не тон - без металла)
    hiss = band(generator.normal(0, 1, len(t)), 2000, 9000, 2) * attack(t - 0.012, 0.001) * decay(t - 0.012, 0.12) * (t >= 0.012)
    body = band(generator.normal(0, 1, len(t)), 80, 700, 4) * attack(t - 0.012, 0.001) * decay(t - 0.012, 0.07) * (t >= 0.012)
    shot = (unit(projectile) * 0.45 + unit(blast) * 0.9 + unit(crack) * 0.8 + unit(mids) * 0.6
        + unit(punch) * 1.0 + unit(body) * 0.6 + unit(hiss) * 0.35)
    return shot * np.clip((seconds - t) / 0.2, 0, 1)


def steady(samples, window_seconds=0.025):
    """шум с ровной громкостью: делится на свою среднеквадратичную огибающую (окно 25 мс).
    У узкополосного шума громкость сама гуляет на десятки процентов, отсюда случайные
    всплески - в варианте D они давали второй пик громкости в середине (29.11.2026)"""
    window = max(1, int(window_seconds * RATE))
    level = np.sqrt(np.convolve(samples ** 2, np.ones(window) / window, 'same'))
    return samples / (level + 1e-9 + 0.05 * np.max(level))


def variant_d(generator):
    """D (29.11.2026): по образцу пользователя (cannon-shot.wav, сам образец в игру не идёт).

    Замер образца: шумовой взрыв без тона (частота пика скачет 40-160 Гц), почти вся энергия
    50-500 Гц, в первые 150 мс пик 100-150 Гц и заметная доля 500-1000 Гц, выше 1 кГц мало;
    громкость почти ровная первые 0,3 с (плотный, перегруженный звук), к 0,4 с падает втрое,
    к 0,8 с - в 15 раз, низкий хвост ниже 150 Гц до ~1,2 с. Здесь то же из шума: ядро
    80-300 Гц с рваной громкостью (взрыв пачками) и слой 70-200 Гц, полка 0,3 с и быстрый
    спад, толчок 62 Гц и короткий хлопок 1-5 кГц в начале, средние 500-2000 Гц первые
    ~50 мс, низкий хвост 50-160 Гц, перегруз tanh. Затем добавлен шум 2-9 кГц на всю длину,
    его громкость следует за громкостью звука; в середине (0,08-0,6 с) он тише, до 35 %.
    Затем (в игре глухо) добавлены средние 500-2000 Гц по громкости и чуть больше 2-9 кГц.
    Затем убран второй пик громкости в середине («двоило»): громкость суммы слоёв задаётся
    явно (steady и заданная огибающая), низ и остальное выравниваются отдельно.
    """
    seconds = 1.5
    t = time(seconds)
    hold = 0.3
    # огибающая: полка с лёгким спадом до 0,3 с, затем быстро гаснет
    # 29.11.2026: «двоило» - громкость проседала на 75 мс и снова поднималась к 225-275 мс.
    # Причина по замеру слоёв: каждый слой ровный, а их сумма (независимые шумы и тон в одной
    # полосе) случайно гаснет и складывается. Теперь громкость всей суммы задаётся явно:
    # сумма делится на свою огибающую (steady) и умножается на заданную - удар в начале,
    # полка до 0,3 с с плавным спадом 1 -> 0,6, затем быстрый спад; пачки мельче (0,15)
    shelf = np.where(t < hold, 1 - 0.4 * t / hold, 0.6 * np.exp(-np.maximum(t - hold, 0) / 0.11))
    target = attack(t, 0.002) * (shelf + 0.3 * decay(t, 0.04))
    choppy = 1 + 0.15 * unit(band(generator.normal(0, 1, len(t)), 0, 25, 2))     # рваные пачки (было 0,45)
    core = band(band(generator.normal(0, 1, len(t)), 80, 300, 2), 0, 600, 4)
    low = band(generator.normal(0, 1, len(t)), 70, 200, 4)
    mids = band(generator.normal(0, 1, len(t)), 500, 2000, 2) * attack(t, 0.001) * decay(t, 0.03)
    punch = pressure_punch(t, 62, 20, 0.12, 2.0)		# спад 0,12 с (было 0,05): без провала после удара
    tail = band(generator.normal(0, 1, len(t)), 50, 160, 4) * attack(t - 0.25, 0.1) * decay(t - 0.25, 0.3) * (t > 0.25)
    crack = band(generator.normal(0, 1, len(t)), 1000, 5000, 2) * attack(t, 0.0003) * decay(t, 0.006)
    body = unit(core) * 1.0 + unit(low) * 0.7 + unit(mids) * 0.4 + unit(punch) * 0.1 + unit(crack) * 0.5
    # низ (ниже 200 Гц) и остальное выравниваются отдельно: иначе ровная общая громкость
    # прячет провалы низа за средними (окно для низа 40 мс - больше периода 40 Гц)
    body_low = band(body, 0, 200, 4)
    body_rest = body - body_low
    body = (steady(body_low, 0.04) * 0.75 + steady(body_rest) * 0.8) * target * choppy
    shot = unit(body) + unit(tail) * 0.2
    shot = np.tanh(unit(shot) * 2.2) / np.tanh(2.2)          # плотный, перегруженный, как образец
    shot = band(shot, 0, 5000, 2)
    # 29.11.2026: высокочастотный шум 2-9 кГц на всю длину, громкость идёт за громкостью
    # самого звука (огибающая - среднеквадратичное значение в окне 20 мс)
    window = int(0.02 * RATE)
    loudness = np.sqrt(np.convolve(shot ** 2, np.ones(window) / window, 'same'))
    hiss = unit(band(generator.normal(0, 1, len(t)), 2000, 9000, 2)) * unit(loudness)
    # в середине (0,08-0,6 с, глубже всего на 0,34 с) шум тише - до 35 % от прежнего
    middle = np.where((t > 0.08) & (t < 0.6), 0.5 - 0.5 * np.cos(2 * np.pi * (t - 0.08) / 0.52), 0.0)
    hiss *= 1 - 0.65 * middle
    # в игре звучало слишком глухо (29.11.2026): средние 500-2000 Гц на всю длину тем же
    # способом (по громкости звука) и шум 2-9 кГц чуть громче (0,4 вместо 0,3)
    mids_noise = unit(band(generator.normal(0, 1, len(t)), 500, 2000, 2)) * unit(loudness)
    # ещё раз: в игре средних над гулом не слышно - по записи вывода игры (Wine) она играет
    # файл без изменений, поэтому громче сам слой: 1,0 вместо 0,35 (доля 500-2000 Гц в теле
    # звука около 10 % вместо 2 %)
    shot = unit(shot) + hiss * 0.4 + mids_noise * 1.0
    # мягкое ограничение пиков: файл нормируется по пику, без него низ стал бы тише на 2 дБ
    shot = np.tanh(unit(shot) * 1.6) / np.tanh(1.6)
    return shot * np.clip((seconds - t) / 0.3, 0, 1)


def main():
    folder = sys.argv[1]
    save(folder, 'tank_a_dry.wav', variant_a(np.random.default_rng(301)))
    save(folder, 'tank_b_heavy.wav', variant_b(np.random.default_rng(302)))
    save(folder, 'tank_c_whip.wav', variant_c(np.random.default_rng(303)))
    save(folder, 'tank_d_sample.wav', variant_d(np.random.default_rng(304)))


if __name__ == '__main__':
    main()
