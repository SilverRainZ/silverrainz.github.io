#!/usr/bin/env python3
"""Compose score comparisons using measured note sizes, not page sizes."""

import argparse
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


def positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError('must be finite and positive')
    return number


def rectangle(image, box):
    if not isinstance(box, list) or len(box) != 4 or any(type(v) is not int for v in box):
        raise ValueError('rectangles must be [x, y, width, height] integer lists')
    x, y, width, height = box
    if x < 0 or y < 0 or width <= 0 or height <= 0:
        raise ValueError('rectangle coordinates must be nonnegative, sizes positive')
    if x + width > image.width or y + height > image.height:
        raise ValueError('rectangle extends beyond its image')
    return image.crop((x, y, x + width, y + height))


def white_image(path):
    with Image.open(path) as source:
        source.load()
        image = ImageOps.exif_transpose(source).convert('RGBA')
    background = Image.new('RGBA', image.size, 'white')
    background.alpha_composite(image)
    return background.convert('RGB')


def compose(left, right, left_height, right_height, target_height, rows=None, font=None,
            labels=('Original', 'Degree score')):
    if any(not math.isfinite(v) or v <= 0 for v in (left_height, right_height, target_height)):
        raise ValueError('note heights must be finite and positive')
    scales = (target_height / left_height, target_height / right_height)
    if rows is None:
        rows = [{'left': [0, 0, *left.size], 'right': [0, 0, *right.size],
                 'left_anchor': 0, 'right_anchor': 0}]
    if not isinstance(rows, list) or not rows:
        raise ValueError('rows must be a nonempty JSON list')
    prepared = []
    for spec in rows:
        if not isinstance(spec, dict) or not {'left', 'right'} <= spec.keys():
            raise ValueError('each row requires left and right rectangles')
        pieces, anchors = [], []
        for side, image, scale in zip(('left', 'right'), (left, right), scales):
            piece = rectangle(image, spec[side])
            anchor = spec.get(f'{side}_anchor', piece.height)
            if type(anchor) not in (int, float) or not math.isfinite(anchor) or not 0 <= anchor <= piece.height:
                raise ValueError('anchors must be finite y offsets within their cropped rectangles')
            width, height = max(1, round(piece.width * scale)), max(1, round(piece.height * scale))
            pieces.append(piece.resize((width, height), Image.Resampling.LANCZOS))
            anchors.append(round(anchor * scale))
        prepared.append((pieces, anchors, str(spec.get('label', ''))))
    widths = [max(pieces[i].width for pieces, _, _ in prepared) for i in (0, 1)]
    pad, gap, header, label_height = 24, 48, 72, 40
    heights = [max(anchors) + max(piece.height - anchor for piece, anchor in zip(pieces, anchors))
               + pad * 2 + (label_height if label else 0)
               for pieces, anchors, label in prepared]
    output = Image.new('RGB', (sum(widths) + gap + 2 * pad, header + sum(heights)), 'white')
    draw = ImageDraw.Draw(output)
    font = font or ImageFont.load_default(size=28)
    starts = (pad, pad + widths[0] + gap)
    for text, x in zip(labels, starts):
        draw.text((x, pad), text, font=font, fill='black')
    y = header
    for (pieces, anchors, label), height in zip(prepared, heights):
        offset = label_height if label else 0
        if label:
            draw.text((pad, y), label, font=font, fill='#555555')
        baseline = y + pad + offset + max(anchors)
        for piece, anchor, x in zip(pieces, anchors, starts):
            output.paste(piece, (x, baseline - anchor))
        draw.line((pad, y + height - 1, output.width - pad, y + height - 1), fill='#dddddd')
        y += height
    draw.line((pad + widths[0] + gap // 2, header,
               pad + widths[0] + gap // 2, output.height), fill='#cccccc')
    return output, scales


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('left', type=Path)
    parser.add_argument('right', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--left-note-height', required=True, type=positive)
    parser.add_argument('--right-note-height', required=True, type=positive)
    parser.add_argument('--target-note-height', default=40, type=positive)
    parser.add_argument('--rows', type=Path, help='JSON rectangles and optional melody-baseline anchors')
    parser.add_argument('--font', type=Path, help='TTF/OTF font for non-ASCII labels')
    parser.add_argument('--left-label', default='Original')
    parser.add_argument('--right-label', default='Degree score')
    args = parser.parse_args()
    try:
        if args.output.resolve() in (args.left.resolve(), args.right.resolve()):
            raise ValueError('output must not overwrite an input image')
        if args.output.suffix.lower() != '.png':
            raise ValueError('output must be a PNG file')
        rows = json.loads(args.rows.read_text()) if args.rows else None
        font = ImageFont.truetype(str(args.font), 28) if args.font else None
        image, scales = compose(white_image(args.left), white_image(args.right),
                                args.left_note_height, args.right_note_height,
                                args.target_note_height, rows, font,
                                (args.left_label, args.right_label))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        image.save(args.output)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        parser.exit(2, f'error: {exc}\n')
    print(json.dumps({'output': str(args.output), 'size': image.size,
                      'left_scale': scales[0], 'right_scale': scales[1]}))


if __name__ == '__main__':
    main()
