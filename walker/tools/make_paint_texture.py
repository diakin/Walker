"""Карта старой краски из двух фотографий (образцы пользователя, 29.11.2026) для bake_walker.py.

Источники - textures/source:
  paint_worn_scratched.png - зелёная краска с царапинами, ржавыми точками и отслоениями до грунта;
  paint_worn_crackle.png   - зелёная краска с мелкими трещинками (кракелюр).
Цвет фотографий не берётся (робот красится своей краской), берётся только рисунок:

  textures/paint_worn.png, 1024 x 1024, бесшовная (повторяется по обеим осям):
    r - яркость краски: 128 - средняя, отклонения из обеих фотографий (царапины, пятна, трещины);
    g - ржавчина: рыжие точки первой фотографии (r > g);
    b - отслоение до грунта: светлые серо-сиреневые пятна первой фотографии (b > g).
  Тёмные трещинки второй фотографии дополнительно пишутся в альфа-канал: 255 - трещина
  (bake_walker.py опускает там рельеф).

Запуск: python3 make_paint_texture.py  (из walker/tools)
"""
import os

import numpy as np
from PIL import Image
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, 'textures', 'source')
OUTPUT = os.path.join(HERE, 'textures', 'paint_worn.png')
SIZE = 1024
DETAIL_BLUR = 120.0      # пиксели: крупнее этого - неровное освещение фотографии, а не краска


def square(image):
    """квадрат из середины, приведённый к SIZE."""
    width, height = image.size
    side = min(width, height)
    left, top = (width - side) // 2, (height - side) // 2
    return image.crop((left, top, left + side, top + side)).resize((SIZE, SIZE), Image.LANCZOS)


def seamless(values):
    """бесшовное повторение: картинка смешивается с собой, сдвинутой на половину; у краёв
    берётся сдвинутая (её края - середина исходной), в середине - исходная."""
    ramp = np.sin(np.linspace(0, np.pi, values.shape[0])) ** 2
    weight = np.minimum.outer(ramp, ramp) if values.ndim == 2 else np.minimum.outer(ramp, ramp)[..., None]
    shifted = np.roll(np.roll(values, values.shape[0] // 2, axis=0), values.shape[1] // 2, axis=1)
    return values * weight + shifted * (1 - weight)


def luminance_detail(rgb):
    """яркость без крупного освещения фотографии, нормированная: стандартное отклонение 1."""
    luminance = rgb @ np.array([0.30, 0.59, 0.11])
    detail = luminance - ndimage.gaussian_filter(luminance, DETAIL_BLUR, mode='wrap')
    return detail / (detail.std() + 1e-9)


def main():
    scratched = np.asarray(square(Image.open(os.path.join(SOURCE, 'paint_worn_scratched.png')).convert('RGB'))).astype(float)
    crackle = np.asarray(square(Image.open(os.path.join(SOURCE, 'paint_worn_crackle.png')).convert('RGB'))).astype(float)

    red, green, blue = scratched[..., 0], scratched[..., 1], scratched[..., 2]
    # ржавчина: рыжее (красный выше зелёного), отслоения: серо-сиреневое (синий выше зелёного)
    rust = np.clip((red - green - 2) / 30, 0, 1)
    flake = np.clip((blue - green + 2) / 22, 0, 1) * np.clip((red - green + 12) / 20, 0, 1)
    rust = ndimage.gaussian_filter(rust, 0.8)
    flake = ndimage.gaussian_filter(flake, 0.8)

    detail_scratched = luminance_detail(scratched)
    detail_crackle = luminance_detail(crackle)
    # трещинки: узкие тёмные линии второй фотографии
    crackle_luminance = crackle @ np.array([0.30, 0.59, 0.11])
    local_mean = ndimage.gaussian_filter(crackle_luminance, 4.0)
    crack = np.clip((local_mean - crackle_luminance - 6) / 18, 0, 1)

    detail = detail_scratched * 0.7 + detail_crackle * 0.45
    detail = seamless(detail)
    rust, flake, crack = seamless(rust), seamless(flake), seamless(crack)
    detail = detail / (detail.std() + 1e-9)

    pixels = np.stack([128 + 42 * np.clip(detail, -3, 3), rust * 255, flake * 255, crack * 255], axis=-1)
    Image.fromarray(np.clip(np.round(pixels), 0, 255).astype(np.uint8), 'RGBA').save(OUTPUT)
    print(f'{OUTPUT}: rust {np.mean(rust > 0.5):.4f}, flake {np.mean(flake > 0.5):.4f}, crack {np.mean(crack > 0.5):.4f}')


if __name__ == '__main__':
    main()
