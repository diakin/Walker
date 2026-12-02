#!/usr/bin/env python3
"""
Ready compressed textures (DDS) for the robots and the weapons (01.12.2026).

Step 2 of walker/docs/texture_compression_plan.md. The engine (renderer/tr_image.c,
R_FindImageFile) looks for <name>.dds before <name>.jpg / <name>.tga and sends the
levels to the video card as they are: no JPG decoding, no mipmaps on the processor,
no compression by the driver. The shaders keep the old names.

    make_dds.py <data folder>                 convert the atlases in place (build_all.sh)
    make_dds.py --folders <folder> ...        the same in these folders (build_site.sh: the statues
                                              and machines of wk_site, 02.12.2026)
    make_dds.py --file <in> <out.dds> bc1|bc3|bc5 one file
    make_dds.py --check <in> bc1|bc3|bc5          quality: PSNR of the top level

Which files (under models/players/*/ and models/robotweapons/):
    *_bump.tga               -> BC5 (two channels, the slopes; the shader reads .rg)
    *.jpg, both sides >= 256 -> BC1 (DXT1, colour without alpha)
    *_color.tga (not icon_)  -> BC3 (DXT5): the atlas of the paint "color" (bake_walker.py,
                                01.12.2026), the share of the paint in the alpha
The originals are removed, so the paks hold one copy. Material masks (*_mask.tga,
four channels) stay as they are: step 3 of the plan.

Mipmaps are made like the engine's R_MipMap: average of 2x2 pixels, rounded down;
a side of 1 averages pairs. The whole chain down to 1x1 is written.

The coder is numpy only (no new dependencies): BC1 - endpoints along the main axis
of the block colours, then two rounds of least squares over the chosen indices;
BC4 (both halves of BC5) - minimum and maximum of the block, eight steps.
"""
import os
import struct
import sys

import numpy as np
from PIL import Image

MIN_COLOUR_SIDE = 256


# ---------------------------------------------------------------- mipmaps

def mip_down(pixels):
    """One level down like R_MipMap in tr_image.c (integer average, rounded down)."""
    height, width = pixels.shape[:2]
    data = pixels.astype(np.int32)
    if width == 1 and height == 1:
        return pixels
    if width == 1 or height == 1:
        flat = data.reshape(-1, data.shape[2])
        flat = (flat[0::2] + flat[1::2]) >> 1
        if width == 1:
            return flat.reshape(height // 2, 1, -1).astype(np.uint8)
        return flat.reshape(1, width // 2, -1).astype(np.uint8)
    summed = data[0::2, 0::2] + data[0::2, 1::2] + data[1::2, 0::2] + data[1::2, 1::2]
    return (summed >> 2).astype(np.uint8)


def mip_chain(pixels):
    levels = [pixels]
    while levels[-1].shape[0] > 1 or levels[-1].shape[1] > 1:
        levels.append(mip_down(levels[-1]))
    return levels


# ---------------------------------------------------------------- blocks

def to_blocks(pixels):
    """(H, W, C) -> (blocks, 16, C), block rows top to bottom, pixels row by row."""
    height, width, channels = pixels.shape
    pad_h = (-height) % 4
    pad_w = (-width) % 4
    if pad_h or pad_w:
        pixels = np.pad(pixels, ((0, pad_h), (0, pad_w), (0, 0)), mode='edge')
    rows = pixels.shape[0] // 4
    cols = pixels.shape[1] // 4
    blocks = pixels.reshape(rows, 4, cols, 4, channels).transpose(0, 2, 1, 3, 4)
    return blocks.reshape(rows * cols, 16, channels), rows, cols


def from_blocks(blocks, rows, cols, height, width):
    channels = blocks.shape[2]
    image = blocks.reshape(rows, cols, 4, 4, channels).transpose(0, 2, 1, 3, 4)
    return image.reshape(rows * 4, cols * 4, channels)[:height, :width]


# ---------------------------------------------------------------- BC1

def quantize_565(colours):
    red = np.clip(np.rint(colours[..., 0] * 31.0 / 255.0), 0, 31).astype(np.int32)
    green = np.clip(np.rint(colours[..., 1] * 63.0 / 255.0), 0, 63).astype(np.int32)
    blue = np.clip(np.rint(colours[..., 2] * 31.0 / 255.0), 0, 31).astype(np.int32)
    return red, green, blue


def expand_565(red, green, blue):
    return np.stack([(red << 3) | (red >> 2), (green << 2) | (green >> 4), (blue << 3) | (blue >> 2)],
                    axis=-1).astype(np.float32)


def bc1_palette(colour0, colour1):
    return np.stack([colour0, colour1, (2.0 * colour0 + colour1) / 3.0, (colour0 + 2.0 * colour1) / 3.0], axis=1)


def nearest_index(pixels, palette):
    dist = ((pixels[:, :, None, :] - palette[:, None, :, :]) ** 2).sum(axis=-1)
    return dist.argmin(axis=2)


def encode_bc1(pixels):
    """(H, W, 3) uint8 -> bytes of BC1 blocks."""
    blocks, rows, cols = to_blocks(pixels[..., :3])
    colours = blocks.astype(np.float32)
    mean = colours.mean(axis=1)
    centred = colours - mean[:, None, :]
    cov = np.einsum('nki,nkj->nij', centred, centred)
    axis = colours.max(axis=1) - colours.min(axis=1) + 1e-3
    for _ in range(8):
        axis = np.einsum('nij,nj->ni', cov, axis)
        norm = np.linalg.norm(axis, axis=1, keepdims=True)
        axis = np.where(norm > 1e-6, axis / np.maximum(norm, 1e-6), np.float32([0.577, 0.577, 0.577]))
    proj = np.einsum('nki,ni->nk', centred, axis)
    end0 = mean + proj.max(axis=1)[:, None] * axis
    end1 = mean + proj.min(axis=1)[:, None] * axis

    weight_of_index = np.float32([1.0, 0.0, 2.0 / 3.0, 1.0 / 3.0])
    for _ in range(2):
        colour0 = expand_565(*quantize_565(np.clip(end0, 0, 255)))
        colour1 = expand_565(*quantize_565(np.clip(end1, 0, 255)))
        index = nearest_index(colours, bc1_palette(colour0, colour1))
        weight0 = weight_of_index[index]
        weight1 = 1.0 - weight0
        aa = (weight0 * weight0).sum(axis=1)
        ab = (weight0 * weight1).sum(axis=1)
        bb = (weight1 * weight1).sum(axis=1)
        ax = np.einsum('nk,nki->ni', weight0, colours)
        bx = np.einsum('nk,nki->ni', weight1, colours)
        det = aa * bb - ab * ab
        good = np.abs(det) > 1e-3
        safe = np.where(good, det, 1.0)[:, None]
        new0 = (bb[:, None] * ax - ab[:, None] * bx) / safe
        new1 = (aa[:, None] * bx - ab[:, None] * ax) / safe
        end0 = np.where(good[:, None], new0, end0)
        end1 = np.where(good[:, None], new1, end1)

    red0, green0, blue0 = quantize_565(np.clip(end0, 0, 255))
    red1, green1, blue1 = quantize_565(np.clip(end1, 0, 255))
    colour0 = expand_565(red0, green0, blue0)
    colour1 = expand_565(red1, green1, blue1)
    index = nearest_index(colours, bc1_palette(colour0, colour1))
    value0 = (red0 << 11) | (green0 << 5) | blue0
    value1 = (red1 << 11) | (green1 << 5) | blue1

    # four colours only when colour0 > colour1; otherwise the decoder makes index 3 black
    swap = value0 < value1
    value0, value1 = np.where(swap, value1, value0), np.where(swap, value0, value1)
    remap = np.int64([1, 0, 3, 2])
    index = np.where(swap[:, None], remap[index], index)
    index = np.where((value0 == value1)[:, None], 0, index)

    bits = (index.astype(np.uint64) << (2 * np.arange(16, dtype=np.uint64))).sum(axis=1)
    out = np.zeros(len(blocks), dtype=[('c0', '<u2'), ('c1', '<u2'), ('bits', '<u4')])
    out['c0'] = value0
    out['c1'] = value1
    out['bits'] = bits.astype(np.uint32)
    return out.tobytes()


def decode_bc1(data, height, width):
    rows = max(1, (height + 3) // 4)
    cols = max(1, (width + 3) // 4)
    blocks = np.frombuffer(data, dtype=[('c0', '<u2'), ('c1', '<u2'), ('bits', '<u4')], count=rows * cols)
    value0 = blocks['c0'].astype(np.int32)
    value1 = blocks['c1'].astype(np.int32)
    colour0 = expand_565(value0 >> 11, (value0 >> 5) & 63, value0 & 31)
    colour1 = expand_565(value1 >> 11, (value1 >> 5) & 63, value1 & 31)
    palette = bc1_palette(colour0, colour1)
    three = value0 <= value1
    palette[three, 2] = (colour0[three] + colour1[three]) / 2.0
    palette[three, 3] = 0.0
    index = (blocks['bits'][:, None].astype(np.uint64) >> (2 * np.arange(16, dtype=np.uint64))) & 3
    pixels = np.take_along_axis(palette, index.astype(np.int64)[:, :, None], axis=1)
    return from_blocks(pixels, rows, cols, height, width)


# ---------------------------------------------------------------- BC4 / BC5

def encode_bc4(channel_blocks):
    """(blocks, 16) uint8 -> (blocks, 8) bytes of BC4."""
    values = channel_blocks.astype(np.float32)
    high = channel_blocks.max(axis=1).astype(np.int32)
    low = channel_blocks.min(axis=1).astype(np.int32)
    steps = np.float32([0, 7, 1, 2, 3, 4, 5, 6])	# share of `low` for indices 0..7 (eight-value mode)
    palette = (high[:, None] * (7.0 - steps) + low[:, None] * steps) / 7.0
    index = np.abs(values[:, :, None] - palette[:, None, :]).argmin(axis=2)
    index = np.where((high == low)[:, None], 0, index)
    bits = (index.astype(np.uint64) << (3 * np.arange(16, dtype=np.uint64))).sum(axis=1)
    out = np.zeros((len(channel_blocks), 8), dtype=np.uint8)
    out[:, 0] = high
    out[:, 1] = low
    for byte in range(6):
        out[:, 2 + byte] = ((bits >> np.uint64(8 * byte)) & np.uint64(255)).astype(np.uint8)
    return out


def encode_bc5(pixels):
    blocks, rows, cols = to_blocks(pixels[..., :2])
    red = encode_bc4(blocks[:, :, 0])
    green = encode_bc4(blocks[:, :, 1])
    return np.concatenate([red, green], axis=1).tobytes()


def decode_bc4(raw):
    high = raw[:, 0].astype(np.float32)
    low = raw[:, 1].astype(np.float32)
    bits = np.zeros(len(raw), dtype=np.uint64)
    for byte in range(6):
        bits |= raw[:, 2 + byte].astype(np.uint64) << np.uint64(8 * byte)
    index = ((bits[:, None] >> (3 * np.arange(16, dtype=np.uint64))) & np.uint64(7)).astype(np.int64)
    eight = np.stack([high, low] + [(high * (7 - k) + low * k) / 7.0 for k in range(1, 7)], axis=1)
    six = np.stack([high, low] + [(high * (5 - k) + low * k) / 5.0 for k in range(1, 5)]
                   + [np.zeros_like(high), np.full_like(high, 255.0)], axis=1)
    palette = np.where((high > low)[:, None], eight, six)
    return np.take_along_axis(palette, index, axis=1)


def encode_bc3(pixels):
    """DXT5: alpha as a BC4 block, then a BC1 colour block (encode_bc1 always gives
    colour0 > colour1 or equal ends with index 0, so the four-colour reading of DXT5 holds)."""
    blocks, rows, cols = to_blocks(pixels[..., 3:4])
    alpha = encode_bc4(blocks[:, :, 0])
    colour = np.frombuffer(encode_bc1(pixels[..., :3]), dtype=np.uint8).reshape(-1, 8)
    return np.concatenate([alpha, colour], axis=1).tobytes()


def decode_bc3(data, height, width):
    rows = max(1, (height + 3) // 4)
    cols = max(1, (width + 3) // 4)
    raw = np.frombuffer(data, dtype=np.uint8, count=rows * cols * 16).reshape(-1, 16)
    alpha = decode_bc4(raw[:, :8])
    colour = decode_bc1(raw[:, 8:].tobytes(), height, width)
    return np.concatenate([colour, from_blocks(alpha[:, :, None], rows, cols, height, width)], axis=2)


def decode_bc5(data, height, width):
    rows = max(1, (height + 3) // 4)
    cols = max(1, (width + 3) // 4)
    raw = np.frombuffer(data, dtype=np.uint8, count=rows * cols * 16).reshape(-1, 16)
    red = decode_bc4(raw[:, :8])
    green = decode_bc4(raw[:, 8:])
    pixels = np.stack([red, green], axis=2)
    return from_blocks(pixels, rows, cols, height, width)


# ---------------------------------------------------------------- DDS file

FORMATS = {'bc1': (b'DXT1', encode_bc1, 3), 'bc3': (b'DXT5', encode_bc3, 4), 'bc5': (b'ATI2', encode_bc5, 2)}


def dds_header(width, height, levels, fourcc, top_size):
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000	# caps height width pixelformat mipmapcount linearsize
    caps = 0x1000 | 0x400000 | 0x8							# texture, mipmap, complex
    pixel_format = struct.pack('<II4sIIIII', 32, 0x4, fourcc, 0, 0, 0, 0, 0)
    header = struct.pack('<IIIIIII', 124, flags, height, width, top_size, 0, levels)
    header += b'\0' * 44 + pixel_format + struct.pack('<IIIII', caps, 0, 0, 0, 0)
    return b'DDS ' + header


def load_pixels(path, kind):
    image = Image.open(path)
    image = image.convert('RGBA' if kind == 'bc3' else 'RGB')
    return np.asarray(image, dtype=np.uint8)


def write_dds(source, target, kind):
    fourcc, encoder, _ = FORMATS[kind]
    pixels = load_pixels(source, kind)
    levels = mip_chain(pixels)
    parts = [encoder(level) for level in levels]
    height, width = pixels.shape[:2]
    with open(target, 'wb') as out:
        out.write(dds_header(width, height, len(levels), fourcc, len(parts[0])))
        for part in parts:
            out.write(part)


def psnr(reference, test):
    error = ((reference.astype(np.float64) - test.astype(np.float64)) ** 2).mean()
    return float('inf') if error == 0 else 10.0 * np.log10(255.0 ** 2 / error)


def check(source, kind):
    pixels = load_pixels(source, kind)
    height, width = pixels.shape[:2]
    if kind == 'bc1':
        decoded = decode_bc1(encode_bc1(pixels), height, width)
        print(f'{source}: BC1 {width}x{height}, PSNR {psnr(pixels, decoded):.2f} dB')
    elif kind == 'bc3':
        decoded = decode_bc3(encode_bc3(pixels), height, width)
        print(f'{source}: BC3 {width}x{height}, PSNR colour {psnr(pixels[..., :3], decoded[..., :3]):.2f} dB, '
              f'alpha {psnr(pixels[..., 3], decoded[..., 3]):.2f} dB')
    else:
        decoded = decode_bc5(encode_bc5(pixels), height, width)
        print(f'{source}: BC5 {width}x{height}, PSNR R+G {psnr(pixels[..., :2], decoded):.2f} dB')


# ---------------------------------------------------------------- the data folder

def kind_of(path):
    name = os.path.basename(path).lower()
    if name.endswith('_bump.tga'):
        return 'bc5'
    if name.endswith('_color.tga') and not name.startswith('icon_'):    # the icon is a 2D image without mipmaps
        return 'bc3'
    if name.endswith('.jpg'):
        with Image.open(path) as image:
            if min(image.size) >= MIN_COLOUR_SIDE:
                return 'bc1'
    return None


def convert_folder(data, folders=None):
    if folders is None:
        folders = []
        players = os.path.join(data, 'models', 'players')
        if os.path.isdir(players):
            folders += [os.path.join(players, name) for name in sorted(os.listdir(players))]
        folders.append(os.path.join(data, 'models', 'robotweapons'))
    count = 0
    before = after = 0
    for folder in folders:
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            source = os.path.join(folder, name)
            kind = kind_of(source)
            if not kind:
                continue
            target = os.path.splitext(source)[0] + '.dds'
            write_dds(source, target, kind)
            before += os.path.getsize(source)
            after += os.path.getsize(target)
            os.remove(source)
            count += 1
    print(f'make_dds: {count} files, {before / 2**20:.1f} MB -> {after / 2**20:.1f} MB (before zip)')


def main(argv):
    if len(argv) == 5 and argv[1] == '--file':
        write_dds(argv[2], argv[3], argv[4])
    elif len(argv) == 4 and argv[1] == '--check':
        check(argv[2], argv[3])
    elif len(argv) >= 3 and argv[1] == '--folders':
        convert_folder(None, argv[2:])
    elif len(argv) == 2:
        convert_folder(argv[1])
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
