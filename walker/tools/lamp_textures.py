"""Текстуры стёкол светильников роботов (WALKER, 30.11.2026).

Раньше светильники были однотонными светящимися прямоугольниками (K7: голубая плашка на крыше,
голубые коробочки на поручнях бёдер) или светящимся отражателем без рисунка (фары STRIZH и
MOLOT). По образцам пользователя (прожектор с матрицей светодиодов, круглая фара с рифлёным
стеклом) стекло светильника получает рисунок:

  lamp_led   - прямоугольная матрица: 2 ряда по 6 ячеек; в каждой круглый отражатель
               (яркая середина, кольца, тёмный край) за тёмным стеклом; блик стекла сверху;
  lamp_lens  - круглое рифлёное стекло: вертикальные рёбра (линзы Френеля), концентрические
               кольца, тёплый жёлто-белый свет, ярче к середине.

Материалы светятся (классы GLOWING в bake_walker.py): рисунок виден и в темноте, без износа.
UV стекла - во весь квадрат 0..1 (k7_lamps.py, make_robots.headlight).
"""
import numpy as np
from PIL import Image

LED_COLUMNS, LED_ROWS = 6, 2


def lamp_led(width=512, height=256):
    """матрица светодиодов: фон - тёмное стекло, ячейки - отражатели со светом."""
    y, x = np.mgrid[0:height, 0:width].astype(float)
    u, v = (x + 0.5) / width, (y + 0.5) / height
    cell_u = u * LED_COLUMNS - np.floor(u * LED_COLUMNS) - 0.5
    cell_v = v * LED_ROWS - np.floor(v * LED_ROWS) - 0.5
    cell_width, cell_height = width / LED_COLUMNS, height / LED_ROWS
    distance = np.hypot(cell_u * cell_width, cell_v * cell_height) / (0.44 * min(cell_width, cell_height))   # 1 - край отражателя
    inside = distance < 1.0
    # отражатель: яркая середина, мягкие кольца граней, к краю темнее
    core = np.exp(-(distance / 0.22) ** 2)
    rings = 0.5 + 0.5 * np.cos(distance * np.pi * 7)
    reflector = np.clip(0.30 + 0.45 * (1 - distance) * (0.75 + 0.25 * rings) + 0.9 * core, 0, 1.4) * inside
    rim = np.exp(-((distance - 1.0) / 0.05) ** 2) * 0.35          # светлый обод отражателя
    glass = 0.08 + 0.05 * (1 - v)                                 # тёмное стекло между ячейками
    value = np.maximum(reflector + rim, glass)
    # блик на стекле: широкая полоса сверху наискосок
    gloss = np.clip(1 - np.abs((u * 0.35 + v) - 0.22) / 0.07, 0, 1) * 0.25
    value = value + gloss
    color = np.stack([value * 0.96, value * 0.98, value * 1.0], axis=-1)
    # рамка стекла по краю
    edge = np.minimum(np.minimum(u, 1 - u) * width, np.minimum(v, 1 - v) * height)
    color *= np.clip(edge / 4.0, 0.25, 1.0)[..., None]
    return Image.fromarray(np.clip(color * 235, 0, 255).astype(np.uint8), 'RGB')


def lamp_lens(size=256, tint=(1.0, 0.9, 0.62)):
    """круглое рифлёное стекло фары: рёбра, кольца, свет ярче к середине."""
    y, x = np.mgrid[0:size, 0:size].astype(float)
    u, v = (x + 0.5) / size * 2 - 1, (y + 0.5) / size * 2 - 1
    radius = np.hypot(u, v)
    ribs = 0.5 + 0.5 * np.cos(u * np.pi * 14)                    # вертикальные рёбра
    rings = 0.5 + 0.5 * np.cos(radius * np.pi * 9)               # концентрические кольца
    light = 0.55 + 0.6 * np.exp(-(radius / 0.6) ** 2)
    value = light * (0.62 + 0.25 * ribs + 0.13 * rings)
    value += 0.35 * np.exp(-(radius / 0.12) ** 2)                # нить лампы за стеклом
    gloss = np.clip(1 - np.hypot(u + 0.35, v + 0.45) / 0.28, 0, 1) ** 2 * 0.5
    value = value + gloss
    value *= np.clip((1.0 - radius) / 0.04, 0.3, 1.0)             # тёмный край у обода
    color = np.stack([value * tint[0], value * tint[1], value * tint[2]], axis=-1)
    return Image.fromarray(np.clip(color * 255, 0, 255).astype(np.uint8), 'RGB')


if __name__ == '__main__':
    import sys
    folder = sys.argv[1] if len(sys.argv) > 1 else '.'
    lamp_led().save(f'{folder}/lamp_led.jpg', quality=92)
    lamp_lens().save(f'{folder}/lamp_lens.jpg', quality=92)
